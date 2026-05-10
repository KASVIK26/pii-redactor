from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status, BackgroundTasks
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from typing import List, Optional
import os
import uuid
from datetime import datetime
from supabase import create_client, Client
from app.core.config import settings
import threading

router = APIRouter()
security = HTTPBearer()

# Function to get Supabase client (initialized when called, not at import)
def get_supabase_client() -> Client:
    return create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)

def get_supabase_auth_client() -> Client:
    return create_client(settings.SUPABASE_URL, settings.SUPABASE_ANON_KEY)

# Auth dependency
async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Verify JWT token and get current user"""
    try:
        # Use anon client to verify token
        supabase_auth = get_supabase_auth_client()
        user_response = supabase_auth.auth.get_user(credentials.credentials)
        
        if user_response.user:
            return user_response.user
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token"
            )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication failed"
        )

class DocumentMetadata(BaseModel):
    id: str
    user_id: str
    filename: str
    original_filename: str
    file_size: int
    file_type: str
    mime_type: str
    storage_path: str
    status: str
    upload_date: str
    processed_date: Optional[str] = None
    created_at: str
    updated_at: str
    metadata: Optional[dict] = None

class DocumentUploadResponse(BaseModel):
    document_id: str
    filename: str
    file_size: int
    file_type: str
    status: str
    message: str
    upload_date: str
    created_at: str
    updated_at: str

class BoundingBoxModel(BaseModel):
    x: float
    y: float
    width: float
    height: float
    scale: Optional[float] = None

class CustomRedactionModel(BaseModel):
    page: int
    bbox: BoundingBoxModel
    type: str
    label: Optional[str] = None

class ApplyRedactionRequest(BaseModel):
    documentId: str
    approvedEntityIds: List[str]
    customRedactions: List[CustomRedactionModel] = []
    modifications: Optional[List[dict]] = None

class RedactionStatsModel(BaseModel):
    totalRedacted: int
    totalPages: int
    processedPages: int
    failedPages: int
    originalFileSize: int
    redactedFileSize: int
    processingTimeMs: int

class ApplyRedactionResponse(BaseModel):
    success: bool
    message: str
    redactedDocumentId: Optional[str] = None
    redactedStoragePath: Optional[str] = None
    downloadUrl: Optional[str] = None
    stats: Optional[RedactionStatsModel] = None
    error: Optional[str] = None

ALLOWED_EXTENSIONS = {'.pdf', '.png', '.jpg', '.jpeg'}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB

def allowed_file(filename: str) -> bool:
    return '.' in filename and \
           os.path.splitext(filename)[1].lower() in ALLOWED_EXTENSIONS

@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    current_user = Depends(get_current_user)
):
    """Upload a document for PII redaction"""
    import time
    import logging
    logger = logging.getLogger(__name__)
    
    start_time = time.time()
    logger.info(f"[UPLOAD] Upload started for file: {file.filename}, user_id: {current_user.id}")
    
    # CRITICAL: Ensure user_profiles entry exists (foreign key constraint)
    try:
        supabase = get_supabase_client()
        logger.info(f"[UPLOAD] Checking if user exists in user_profiles: {current_user.id}")
        
        # Check if user exists in user_profiles
        user_check = supabase.table("user_profiles").select("id").eq("id", current_user.id).execute()
        
        if not user_check.data:
            # User doesn't exist - create entry
            logger.warning(f"[UPLOAD] User {current_user.id} not in user_profiles, creating entry")
            user_create = supabase.table("user_profiles").insert({
                "id": current_user.id,
                "email": current_user.email or "unknown@example.com"
            }).execute()
            logger.info(f"[UPLOAD] User profile created for {current_user.id}")
        else:
            logger.info(f"[UPLOAD] User profile already exists for {current_user.id}")
    except Exception as e:
        logger.error(f"[UPLOAD] Error ensuring user_profiles entry: {str(e)}", exc_info=True)
        # Don't fail the upload, continue and see if the insert works
    
    # Validate file
    read_start = time.time()
    content = await file.read()
    read_time = time.time() - read_start
    logger.info(f"[UPLOAD] File read: {len(content)} bytes in {read_time:.2f}s")
    
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File size exceeds maximum limit of 10MB"
        )
    document_id = str(uuid.uuid4())
    file_extension = os.path.splitext(file.filename)[1]
    storage_path = f"{document_id}{file_extension}"
    try:
        supabase = get_supabase_client()
        
        # Upload to Supabase Storage
        storage_start = time.time()
        storage_response = supabase.storage.from_("documents").upload(
            storage_path, 
            content,
            file_options={"content-type": file.content_type}
        )
        storage_time = time.time() - storage_start
        logger.info(f"Storage upload: {storage_time:.2f}s")
        
        # Check for upload errors - Supabase storage response format varies
        if hasattr(storage_response, 'error') and storage_response.error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to upload file to storage: {storage_response.error}"
            )
        
        # Save metadata to database
        db_start = time.time()
        logger.info(f"[UPLOAD] Inserting document to DB - document_id: {document_id}, user_id: {current_user.id}")
        
        db_response = supabase.table("documents").insert({
            "id": document_id,
            "user_id": current_user.id,
            "filename": file.filename,
            "original_filename": file.filename,
            "file_size": len(content),
            "file_type": file_extension[1:] if file_extension else "unknown",
            "mime_type": file.content_type,
            "storage_path": storage_path,
            "status": "queued"
        }).execute()
        db_time = time.time() - db_start
        logger.info(f"[UPLOAD] DB insert: {db_time:.2f}s - response_data: {db_response.data}")
        
        if not db_response.data:
            logger.error(f"[UPLOAD] DB insert failed - no data in response. Response: {db_response}")
        
        if hasattr(db_response, 'error') and db_response.error:
            logger.error(f"[UPLOAD] DB insert error: {db_response.error}")
        
        if not db_response.data or (hasattr(db_response, 'error') and db_response.error):
            # Clean up storage if DB insert fails
            supabase.storage.from_("documents").remove([storage_path])
            error_msg = db_response.error if hasattr(db_response, 'error') else "Unknown database error"
            logger.error(f"[UPLOAD] DB insert failed, cleaning up storage: {error_msg}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to save document metadata: {error_msg}"
            )
        
        # Queue background processing for PII detection/redaction
        # Use threading instead of BackgroundTasks for more reliable execution
        thread = threading.Thread(
            target=process_document_task,
            args=(document_id, storage_path, file.content_type),
            daemon=False
        )
        thread.start()
        
        total_time = time.time() - start_time
        logger.info(f"Upload complete in {total_time:.2f}s - returning response")
        
        # Return immediate response with full document metadata
        now_iso = datetime.utcnow().isoformat()
        return DocumentUploadResponse(
            document_id=document_id,
            filename=file.filename,
            file_size=len(content),
            file_type=file_extension[1:] if file_extension else "unknown",
            status="queued",
            message="File uploaded and queued for processing",
            upload_date=now_iso,
            created_at=now_iso,
            updated_at=now_iso
        )
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        logger.error(f"Upload failed: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Upload failed: {str(e)}"
        )
# Background task for processing document
def process_document_task(document_id: str, storage_path: str, mime_type: str):
    import tempfile
    import os
    import json
    import numpy as np
    from app.services.ocr_service import OCRService
    from app.services.pii_detection_service import PIIDetectionService
    from app.services.redaction_service import RedactionService
    import logging
    import time
    
    logger = logging.getLogger("process_document_task")
    
    # Log that thread actually started (with timestamp for debugging)
    start_time = time.time()
    logger.info(f"[THREAD START] Processing document {document_id} at {start_time}")
    logger.info(f"[THREAD] Storage path: {storage_path}, MIME type: {mime_type}")
    
    logger.info(f"[TASK START] Processing document {document_id}")
    
    def make_json_serializable(obj):
        """Convert numpy types to Python native types for JSON serialization"""
        if isinstance(obj, np.integer):
            return int(obj)
        elif isinstance(obj, np.floating):
            return float(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        elif isinstance(obj, dict):
            return {key: make_json_serializable(value) for key, value in obj.items()}
        elif isinstance(obj, list):
            return [make_json_serializable(item) for item in obj]
        else:
            return obj
    
    def get_and_merge_metadata(supabase, doc_id: str, new_metadata: dict):
        """Fetch current metadata and merge with new updates"""
        try:
            result = supabase.table("documents").select("metadata").eq("id", doc_id).execute()
            if result.data and result.data[0].get("metadata"):
                current_metadata = result.data[0]["metadata"]
                if isinstance(current_metadata, dict):
                    # Merge: keep existing fields, update with new ones
                    merged = {**current_metadata, **new_metadata}
                    return merged
        except Exception as e:
            logger.warning(f"Could not fetch current metadata for {doc_id}: {str(e)}")
        
        # If fetch fails or no existing metadata, return just the new metadata
        return new_metadata
    
    supabase = get_supabase_client()
    
    try:
        logger.info(f"[TASK] Setting document status to 'processing' for {document_id}")
        supabase.table("documents").update({"status": "processing"}).eq("id", document_id).execute()
        
        # Download file from Supabase Storage
        logger.info(f"[TASK] Downloading file from storage: {storage_path}")
        
        # Update metadata to show we're downloading
        merged_metadata = get_and_merge_metadata(supabase, document_id, {
            "stage": "downloading",
            "started_at": str(np.datetime64('now'))
        })
        supabase.table("documents").update({
            "metadata": merged_metadata
        }).eq("id", document_id).execute()
        
        try:
            file_response = supabase.storage.from_("documents").download(storage_path)
            logger.info(f"[TASK] Download response received: {type(file_response)}")
        except Exception as e:
            logger.error(f"[TASK] File download failed: {str(e)}", exc_info=True)
            supabase.table("documents").update({
                "status": "failed",
                "metadata": {"error": f"File download failed: {str(e)}", "stage": "download_error"}
            }).eq("id", document_id).execute()
            return
        
        # Handle different response formats
        file_bytes = None
        if hasattr(file_response, 'data') and file_response.data:
            file_bytes = file_response.data
            logger.info(f"[TASK] Got file from response.data: {len(file_bytes)} bytes")
        elif isinstance(file_response, bytes):
            file_bytes = file_response
            logger.info(f"[TASK] Got file as bytes: {len(file_bytes)} bytes")
        else:
            logger.error(f"[TASK] Unexpected response format for document {document_id}: {type(file_response)}")
            supabase.table("documents").update({
                "status": "failed",
                "metadata": {"error": "Failed to download file from storage", "stage": "download"}
            }).eq("id", document_id).execute()
            return
            
        if not file_bytes:
            logger.error(f"[TASK] No file data received for document {document_id}")
            supabase.table("documents").update({
                "status": "failed", 
                "metadata": {"error": "No file data received", "stage": "download"}
            }).eq("id", document_id).execute()
            return
            
        logger.info(f"[TASK] Successfully downloaded {len(file_bytes)} bytes for document {document_id}")
        
        # Update status to indicate download completed
        merged_metadata = get_and_merge_metadata(supabase, document_id, {
            "stage": "download_complete",
            "file_size_downloaded": len(file_bytes)
        })
        supabase.table("documents").update({
            "status": "processing",
            "metadata": merged_metadata
        }).eq("id", document_id).execute()
        
        # Save to temp file
        with tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(storage_path)[1]) as tmp_file:
            tmp_file.write(file_bytes)
            tmp_file_path = tmp_file.name
        logger.info(f"[TASK] Created temp file: {tmp_file_path}")
        
        # OCR
        logger.info(f"[TASK] Starting OCR for document {document_id}, mime_type: {mime_type}")
        merged_metadata = get_and_merge_metadata(supabase, document_id, {
            "stage": "ocr_starting",
            "file_size_downloaded": len(file_bytes)
        })
        supabase.table("documents").update({
            "metadata": merged_metadata
        }).eq("id", document_id).execute()
        
        try:
            ocr = OCRService()
            logger.info(f"[TASK] OCR service initialized")
            if mime_type == "application/pdf":
                logger.info(f"[TASK] Extracting text from PDF")
                ocr_result = ocr.extract_text_from_pdf(tmp_file_path)
                full_text = " ".join([p['text'] for p in ocr_result['pages']])
                blocks = [b for p in ocr_result['pages'] for b in p['blocks']]
            else:
                logger.info(f"[TASK] Extracting text from image")
                ocr_result = ocr.extract_text_from_image(tmp_file_path)
                full_text = ocr_result['full_text']
                blocks = ocr_result['text_blocks']
                
            logger.info(f"[TASK] OCR completed for document {document_id}, extracted {len(full_text)} characters")
            merged_metadata = get_and_merge_metadata(supabase, document_id, {
                "stage": "ocr_complete",
                "text_length": len(full_text),
                "file_size_downloaded": len(file_bytes)
            })
            supabase.table("documents").update({
                "metadata": merged_metadata
            }).eq("id", document_id).execute()
            
        except Exception as e:
            logger.error(f"[TASK] OCR failed for document {document_id}: {str(e)}", exc_info=True)
            supabase.table("documents").update({
                "status": "failed",
                "metadata": {"stage": "ocr_failed", "error": str(e), "file_size_downloaded": len(file_bytes)}
            }).eq("id", document_id).execute()
            full_text = ""
            blocks = []
        
        # PII Detection
        logger.info(f"[TASK] Starting PII detection for document {document_id}")
        merged_metadata = get_and_merge_metadata(supabase, document_id, {
            "stage": "pii_detection_starting",
            "text_length": len(full_text),
            "file_size_downloaded": len(file_bytes)
        })
        supabase.table("documents").update({
            "metadata": merged_metadata
        }).eq("id", document_id).execute()
        
        try:
            pii = PIIDetectionService()
            logger.info(f"[TASK] PII detection service initialized")
            entities = pii.detect_pii(full_text)
            
            # Detailed entity breakdown logging
            entity_breakdown = {}
            entity_methods = {}
            for entity in entities:
                label = entity.get('label', 'UNKNOWN')
                method = entity.get('method', 'unknown')
                
                entity_breakdown[label] = entity_breakdown.get(label, 0) + 1
                if method not in entity_methods:
                    entity_methods[method] = {}
                entity_methods[method][label] = entity_methods[method].get(label, 0) + 1
            
            logger.info(f"[TASK] PII detection completed for document {document_id}: {len(entities)} total entities")
            logger.info(f"[TASK] Entity breakdown by type: {entity_breakdown}")
            logger.info(f"[TASK] Entity breakdown by detection method: {entity_methods}")
            
            merged_metadata = get_and_merge_metadata(supabase, document_id, {
                "stage": "pii_detection_complete",
                "entities_found": len(entities),
                "text_length": len(full_text),
                "file_size_downloaded": len(file_bytes)
            })
            supabase.table("documents").update({
                "metadata": merged_metadata
            }).eq("id", document_id).execute()
            
        except Exception as e:
            logger.error(f"[TASK] PII detection failed for document {document_id}: {str(e)}", exc_info=True)
            supabase.table("documents").update({
                "status": "failed",
                "metadata": {"stage": "pii_detection_failed", "error": str(e), "text_length": len(full_text), "file_size_downloaded": len(file_bytes)}
            }).eq("id", document_id).execute()
            entities = []
        
        # Redaction
        logger.info(f"[TASK] Starting redaction for document {document_id}")
        merged_metadata = get_and_merge_metadata(supabase, document_id, {
            "stage": "redaction_starting",
            "entities_found": len(entities),
            "text_length": len(full_text),
            "file_size_downloaded": len(file_bytes)
        })
        supabase.table("documents").update({
            "metadata": merged_metadata
        }).eq("id", document_id).execute()
        
        try:
            redactor = RedactionService()
            logger.info(f"[TASK] Redaction service initialized")
            redacted_path = tmp_file_path.replace('.', '_redacted.', 1)
            logger.info(f"[TASK] Redacting to: {redacted_path}")
            redaction_result = redactor.redact_document(tmp_file_path, redacted_path, entities)
            logger.info(f"[TASK] Redaction completed for document {document_id}")
            merged_metadata = get_and_merge_metadata(supabase, document_id, {
                "stage": "redaction_complete",
                "entities_found": len(entities),
                "text_length": len(full_text),
                "file_size_downloaded": len(file_bytes)
            })
            supabase.table("documents").update({
                "metadata": merged_metadata
            }).eq("id", document_id).execute()
            
        except Exception as e:
            logger.error(f"[TASK] Redaction failed for document {document_id}: {str(e)}", exc_info=True)
            supabase.table("documents").update({
                "status": "failed",
                "metadata": {"stage": "redaction_failed", "error": str(e), "entities_found": len(entities), "text_length": len(full_text), "file_size_downloaded": len(file_bytes)}
            }).eq("id", document_id).execute()
            # If redaction fails, just copy the original file
            import shutil
            redacted_path = tmp_file_path.replace('.', '_redacted.', 1)
            shutil.copy2(tmp_file_path, redacted_path)
        
        # Upload redacted file
        logger.info(f"[TASK] Uploading redacted file for document {document_id}")
        merged_metadata = get_and_merge_metadata(supabase, document_id, {
            "stage": "upload_starting",
            "entities_found": len(entities),
            "text_length": len(full_text),
            "file_size_downloaded": len(file_bytes)
        })
        supabase.table("documents").update({
            "metadata": merged_metadata
        }).eq("id", document_id).execute()
        
        with open(redacted_path, "rb") as f:
            redacted_bytes = f.read()
        
        # Ensure storage_path doesn't have "documents/" prefix (for new documents)
        # In case old documents have it, strip it out (including multiple prefixes)
        clean_storage_path = storage_path
        while clean_storage_path.startswith("documents/"):
            clean_storage_path = clean_storage_path.replace("documents/", "", 1)
        
        redacted_storage_path = clean_storage_path.replace('.', '_redacted.', 1)
        
        logger.info(f"[TASK] Uploading to storage: {redacted_storage_path}")
        upload_result = supabase.storage.from_("documents").upload(
            redacted_storage_path,
            redacted_bytes,
            file_options={"content-type": mime_type}
        )
        
        logger.info(f"[TASK] Upload completed for document {document_id}")
        
        # Update DB with processed status and redacted file path
        merged_metadata = get_and_merge_metadata(supabase, document_id, {
            "stage": "completed",
            "entities": make_json_serializable(entities), 
            "redacted_storage_path": redacted_storage_path,
            "entities_found": len(entities),
            "text_length": len(full_text),
            "file_size_downloaded": len(file_bytes),
            "redacted_file_size": len(redacted_bytes)
        })
        supabase.table("documents").update({
            "status": "processed",
            "metadata": merged_metadata
        }).eq("id", document_id).execute()
        logger.info(f"[TASK] COMPLETED - DB updated with redacted_storage_path for {document_id}")
        logger.info(f"[TASK END] Processing completed successfully for document {document_id}")
        
        # Store entities in simplified redaction session (optional)
        try:
            # Note: We'll skip this for now since we don't have proper user context in background task
            # The entities are already stored in documents.metadata.entities which is sufficient
            # Users can create redaction sessions from the frontend when needed
            logger.info(f"[TASK] Entities stored in document metadata for {document_id}")
        except Exception as e:
            logger.warning(f"[TASK] Note: {str(e)}")
            # Don't fail the whole process
        
        # Cleanup temp files
        try:
            os.remove(tmp_file_path)
            os.remove(redacted_path)
            logger.info(f"[TASK] Cleaned up temp files")
        except Exception as e:
            logger.warning(f"[TASK] Could not clean up temp files: {str(e)}")
            
    except Exception as e:
        logger.error(f"[TASK] FAILED - General error for document {document_id}: {str(e)}", exc_info=True)
        try:
            supabase.table("documents").update({
                "status": "failed",
                "metadata": {"stage": "general_error", "error": str(e)}
            }).eq("id", document_id).execute()
        except Exception as db_err:
            logger.error(f"[TASK] Could not update database with error status: {str(db_err)}")


@router.get("/", response_model=List[DocumentMetadata])
async def list_documents(current_user = Depends(get_current_user)):
    """List all documents for the authenticated user"""
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        supabase = get_supabase_client()
        
        # Filter by user_id in query (explicitly, since RLS uses auth.uid())
        # With service role key, RLS policies don't apply, but we filter anyway for security
        response = supabase.table("documents").select("*").eq("user_id", current_user.id).execute()
        
        if not response.data:
            return []
        
        # Ensure we only return this user's documents
        user_docs = [doc for doc in response.data if doc.get('user_id') == current_user.id]
        logger.info(f"[LIST] Found {len(user_docs)} documents for user {current_user.id}")
        return user_docs
        
    except Exception as e:
        logger.error(f"[LIST] Error fetching documents for user {current_user.id}: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch documents: {str(e)}"
        )

@router.get("/{document_id}", response_model=DocumentMetadata)
async def get_document(
    document_id: str,
    current_user = Depends(get_current_user)
):
    """Get document metadata by ID"""
    
    try:
        supabase = get_supabase_client()
        response = supabase.table("documents").select("*").eq("id", document_id).eq("user_id", current_user.id).execute()
        
        if not response.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found"
            )
        
        return response.data[0]
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch document: {str(e)}"
        )

@router.get("/{document_id}/file")
async def get_document_file(
    document_id: str,
    redacted: bool = False
):
    """Get the document file (original or redacted)"""
    
    try:
        supabase = get_supabase_client()
        
        # Get document metadata
        doc_response = supabase.table("documents").select("*").eq("id", document_id).execute()
        
        if not doc_response.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found"
            )
        
        document = doc_response.data[0]
        
        # Determine which file to serve
        if redacted and document.get("metadata", {}).get("redacted_storage_path"):
            file_path = document["metadata"]["redacted_storage_path"]
        else:
            file_path = document["storage_path"]
        
        # Download file from Supabase Storage
        file_response = supabase.storage.from_("documents").download(file_path)
        
        # Handle different response formats
        file_bytes = None
        if hasattr(file_response, 'data') and file_response.data:
            file_bytes = file_response.data
        elif isinstance(file_response, bytes):
            file_bytes = file_response
        
        if not file_bytes:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="File not found"
            )
        
        # Determine content type
        content_type = document.get("mime_type", "application/octet-stream")
        
        from fastapi.responses import Response
        return Response(
            content=file_bytes,
            media_type=content_type,
            headers={
                "Content-Disposition": f"inline; filename=\"{document['original_filename']}\""
            }
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to serve document file: {str(e)}"
        )

@router.get("/{document_id}/download")
async def download_document(
    document_id: str,
    redacted: bool = False,
    current_user = Depends(get_current_user)
):
    """Download the document file (original or redacted)"""
    import time
    import logging
    import uuid
    logger = logging.getLogger(__name__)
    
    # Generate unique request ID for this download
    request_id = str(uuid.uuid4())[:8]
    start_time = time.time()
    logger.info(f"[DOWNLOAD {request_id}] Started: document_id={document_id}, redacted={redacted}, user={current_user.id}")
    
    try:
        supabase = get_supabase_client()
        
        # Get document metadata
        db_start = time.time()
        doc_response = supabase.table("documents").select("*").eq("id", document_id).execute()
        db_time = time.time() - db_start
        logger.info(f"[DOWNLOAD {request_id}] DB query: {db_time:.2f}s")
        
        if not doc_response.data:
            logger.error(f"[DOWNLOAD {request_id}] Document not found: {document_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found"
            )
        
        document = doc_response.data[0]
        logger.info(f"[DOWNLOAD {request_id}] Document owner: {document['user_id']}, requested by: {current_user.id}")
        
        # Verify ownership
        if document["user_id"] != current_user.id:
            logger.error(f"[DOWNLOAD {request_id}] Access denied: document owner={document['user_id']}, user={current_user.id}")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to download this document"
            )
        
        # Determine which file to serve
        if redacted:
            # Check if document has been processed and has redacted file
            if document.get("status") != "processed":
                logger.error(f"[DOWNLOAD {request_id}] Document not processed yet: status={document['status']}")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Document has not been processed yet (status: {document['status']})"
                )
            
            redacted_path = document.get("metadata", {}).get("redacted_storage_path") if document.get("metadata") else None
            
            if not redacted_path:
                logger.error(f"[DOWNLOAD {request_id}] No redacted file found for: {document_id}")
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Redacted file not found"
                )
            
            file_path = redacted_path
            # Clean path
            while file_path.startswith("documents/"):
                file_path = file_path.replace("documents/", "", 1)
            
            filename = document['original_filename'].rsplit('.', 1)[0] + '_redacted.' + document['original_filename'].rsplit('.', 1)[1] if '.' in document['original_filename'] else document['original_filename'] + '_redacted'
            logger.info(f"[DOWNLOAD {request_id}] Serving redacted file: {file_path} as {filename}")
        else:
            file_path = document["storage_path"]
            filename = document['original_filename']
            logger.info(f"[DOWNLOAD {request_id}] Serving original file: {file_path} as {filename}")
        
        # Download file from Supabase Storage
        download_start = time.time()
        try:
            file_response = supabase.storage.from_("documents").download(file_path)
        except Exception as storage_error:
            logger.error(f"[DOWNLOAD {request_id}] Storage download error: {str(storage_error)}")
            raise
        download_time = time.time() - download_start
        logger.info(f"[DOWNLOAD {request_id}] Storage download: {download_time:.2f}s")
        
        # Handle different response formats
        file_bytes = None
        if hasattr(file_response, 'data') and file_response.data:
            file_bytes = file_response.data
        elif isinstance(file_response, bytes):
            file_bytes = file_response
        
        if not file_bytes:
            logger.error(f"[DOWNLOAD {request_id}] File bytes empty for: {file_path}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="File not found in storage"
            )
        
        # Determine content type
        content_type = document.get("mime_type", "application/octet-stream")
        
        total_time = time.time() - start_time
        logger.info(f"[DOWNLOAD {request_id}] Complete: {len(file_bytes)} bytes in {total_time:.2f}s, serving as {filename}")
        
        from fastapi.responses import StreamingResponse
        import io
        return StreamingResponse(
            io.BytesIO(file_bytes),
            media_type=content_type,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Length": str(len(file_bytes))
            }
        )
    
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        logger.error(f"[DOWNLOAD {request_id}] Error: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to download document: {str(e)}"
        )

@router.delete("/{document_id}")
async def delete_document(
    document_id: str,
    current_user = Depends(get_current_user)
):
    """Delete a document"""
    
    try:
        supabase = get_supabase_client()
        
        print(f"[DEBUG] Attempting to delete document: {document_id} for user: {current_user.id}")
        
        # Get document to verify ownership and get storage path
        doc_response = supabase.table("documents").select("*").eq("id", document_id).eq("user_id", current_user.id).execute()
        
        print(f"[DEBUG] Query result: {doc_response.data}")
        
        if not doc_response.data:
            print(f"[DEBUG] Document not found - trying alternative queries")
            
            # Try checking if document exists at all
            all_doc_response = supabase.table("documents").select("id, user_id").eq("id", document_id).execute()
            print(f"[DEBUG] Document exists in DB: {all_doc_response.data}")
            
            if all_doc_response.data:
                doc_user_id = all_doc_response.data[0].get("user_id")
                print(f"[DEBUG] Document belongs to user: {doc_user_id}, request from user: {current_user.id}")
            
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found or you don't have permission to delete it"
            )
        
        document = doc_response.data[0]
        
        # Build list of files to delete (do this before removing DB row so we can pass paths to background worker)
        files_to_delete = [document["storage_path"]]
        # Also delete redacted file if it exists
        redacted_path = document.get("metadata", {}).get("redacted_storage_path")
        if redacted_path:
            files_to_delete.append(redacted_path)

        # Delete from database first to provide a fast response to the client.
        # Removing the DB row is generally quicker than storage operations, but
        # deleting a document with many child rows can still be slow. Measure time
        # and log it for future improvements.
        import time
        db_start = time.time()
        db_result = supabase.table("documents").delete().eq("id", document_id).eq("user_id", current_user.id).execute()
        db_time = time.time() - db_start
        print(f"[DEBUG] DB delete time for {document_id}: {db_time:.2f}s")

        # Start background thread to remove files from storage (don't block response)
        def _delete_files_from_storage(paths: list):
            try:
                sb = get_supabase_client()
                # Guard against empty list
                to_remove = [p for p in paths if p]
                if not to_remove:
                    return
                try:
                    sb.storage.from_("documents").remove(to_remove)
                except Exception as storage_err:
                    # Log and ignore; files can be cleaned up later by maintenance job
                    import logging
                    logging.getLogger(__name__).warning(f"Storage cleanup failed for {paths}: {storage_err}")
            except Exception:
                # Ensure background thread does not crash loudly
                pass

        import threading
        cleanup_thread = threading.Thread(target=_delete_files_from_storage, args=(files_to_delete,), daemon=True)
        cleanup_thread.start()

        print(f"[DEBUG] Document {document_id} deleted from DB, storage cleanup scheduled")
        return {"message": "Document deleted successfully"}
    except HTTPException:
        raise
    except Exception as e:
        print(f"[DEBUG] Error deleting document: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete document: {str(e)}"
        )


@router.get("/{document_id}/download-redacted")
async def download_redacted_document_alt(
    document_id: str,
    current_user = Depends(get_current_user)
):
    """Download the redacted version of a document"""
    
    try:
        print(f"[Download] ===== STARTING DOWNLOAD =====")
        print(f"[Download] Document ID: {document_id}")
        print(f"[Download] Current user ID: {current_user.id}")
        
        supabase = get_supabase_client()
        
        # Get document by ID
        print(f"[Download] Fetching document from database...")
        doc_response = supabase.table("documents").select("*").eq("id", document_id).execute()
        
        print(f"[Download] Query returned {len(doc_response.data) if doc_response.data else 0} documents")
        
        if not doc_response.data:
            print(f"[Download] ERROR: Document not found")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found"
            )
        
        document = doc_response.data[0]
        print(f"[Download] Document owner: {document.get('user_id')}")
        print(f"[Download] Document status: {document.get('status')}")
        
        # Verify ownership
        if document.get("user_id") != current_user.id:
            print(f"[Download] ERROR: User mismatch!")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to download this document"
            )
        
        if document["status"] != "processed":
            print(f"[Download] ERROR: Document status is '{document['status']}', expected 'processed'")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Document has not been processed yet (status: {document['status']})"
            )
        
        print(f"[Download] Status check passed. Status: 'processed'")
        
        # Get redacted file path from metadata
        redacted_path = document.get("metadata", {}).get("redacted_storage_path")
        print(f"[Download] Redacted path from metadata: {redacted_path}")
        
        if not redacted_path:
            print(f"[Download] ERROR: No redacted_storage_path in metadata")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Redacted file not found"
            )
        
        # Clean path to handle old documents with "documents/" prefix
        clean_redacted_path = redacted_path
        while clean_redacted_path.startswith("documents/"):
            clean_redacted_path = clean_redacted_path.replace("documents/", "", 1)
        
        print(f"[Download] Attempting to download from paths...")
        
        # Download redacted file from storage with fallback paths
        file_response = None
        paths_to_try = [
            clean_redacted_path,  # Try: 78e72506..._redacted.pdf
            f"documents/{clean_redacted_path}",  # Try: documents/78e72506..._redacted.pdf (for nested old uploads)
        ]
        
        for attempt_path in paths_to_try:
            print(f"[Download] Trying path: {attempt_path}")
            try:
                file_response = supabase.storage.from_("documents").download(attempt_path)
                print(f"[Download] SUCCESS: Downloaded from {attempt_path}")
                print(f"[Download] Response type: {type(file_response)}")
                print(f"[Download] Response attributes: {dir(file_response)}")
                print(f"[Download] Response value: {file_response if isinstance(file_response, bytes) else 'not bytes'}")
                break
            except Exception as e:
                print(f"[Download] Failed to download from {attempt_path}: {e}")
                continue
        
        print(f"[Download] After loop - file_response type: {type(file_response)}")
        
        # The response might be bytes directly, not an object with .data
        file_data = None
        if isinstance(file_response, bytes):
            print(f"[Download] Response is bytes directly. Size: {len(file_response)}")
            file_data = file_response
        elif hasattr(file_response, 'data') and file_response.data:
            print(f"[Download] Response has .data attribute. Size: {len(file_response.data)}")
            file_data = file_response.data
        else:
            print(f"[Download] ERROR: Response is neither bytes nor has .data attribute")
            print(f"[Download] Response: {file_response}")
        
        if not file_data:
            print(f"[Download] ERROR: File data is empty or invalid")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Redacted file not found in storage"
            )
        
        print(f"[Download] File data ready. Size: {len(file_data)} bytes")
        
        # Return file as download
        import io
        
        # Generate filename for download
        original_name = document["original_filename"]
        name_parts = original_name.rsplit('.', 1)
        if len(name_parts) == 2:
            redacted_filename = f"{name_parts[0]}_redacted.{name_parts[1]}"
        else:
            redacted_filename = f"{original_name}_redacted"
        
        print(f"[Download] Returning file as download: {redacted_filename}")
        print(f"[Download] ===== DOWNLOAD COMPLETE - RETURNING STREAMED RESPONSE =====")
        
        return StreamingResponse(
            io.BytesIO(file_data),
            media_type=document["mime_type"],
            headers={"Content-Disposition": f"attachment; filename={redacted_filename}"}
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to download document: {str(e)}"
        )


@router.post("/{document_id}/apply-redaction", response_model=ApplyRedactionResponse)
async def apply_redaction(
    background_tasks: BackgroundTasks,
    document_id: str,
    request: ApplyRedactionRequest,
    current_user = Depends(get_current_user)
):
    """
    Apply approved redactions to a document
    
    - Downloads original document
    - Applies redactions to approved entities and custom redactions
    - Saves redacted PDF to storage
    - Updates document metadata
    - Returns download URL
    """
    import time
    from app.services.redaction_service import apply_redactions_to_pdf
    
    start_time = time.time()
    
    try:
        supabase = get_supabase_client()
        
        # Verify document exists and belongs to user
        doc_response = supabase.table("documents").select("*").eq("id", document_id).execute()
        
        if not doc_response.data or len(doc_response.data) == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found"
            )
        
        document = doc_response.data[0]
        
        # Verify ownership
        if document["user_id"] != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this document"
            )
        
        # Download original document
        storage_path = document["storage_path"]
        clean_storage_path = storage_path
        while clean_storage_path.startswith("documents/"):
            clean_storage_path = clean_storage_path.replace("documents/", "", 1)
        
        file_response = None
        paths_to_try = [clean_storage_path, f"documents/{clean_storage_path}"]
        
        for attempt_path in paths_to_try:
            try:
                file_response = supabase.storage.from_("documents").download(attempt_path)
                break
            except Exception:
                continue
        
        if not file_response:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Original document file not found"
            )
        
        # Extract file bytes (handle both response formats)
        file_bytes = None
        if isinstance(file_response, bytes):
            file_bytes = file_response
        elif hasattr(file_response, 'data') and file_response.data:
            file_bytes = file_response.data
        
        if not file_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to read document file"
            )
        
        original_file_size = len(file_bytes)
        
        # Prepare redactions data
        redactions_data = {
            "approved_entity_ids": request.approvedEntityIds,
            "custom_redactions": [
                {
                    "page": r.page,
                    "bbox": {
                        "x": r.bbox.x,
                        "y": r.bbox.y,
                        "width": r.bbox.width,
                        "height": r.bbox.height,
                        "scale": r.bbox.scale
                    },
                    "type": r.type,
                    "label": r.label
                }
                for r in request.customRedactions
            ]
        }
        
        # Get entities from document metadata to pass to redaction service
        entities_for_redaction = document.get("metadata", {}).get("entities", [])
        
        # Apply redactions using redaction service
        redacted_bytes, stats = apply_redactions_to_pdf(
            file_bytes=file_bytes,
            redactions=redactions_data,
            document_id=document_id,
            entities=entities_for_redaction
        )
        
        redacted_file_size = len(redacted_bytes)
        
        # Generate filename for redacted document
        original_filename = document["original_filename"]
        name_parts = original_filename.rsplit('.', 1)
        if len(name_parts) == 2:
            redacted_filename = f"{name_parts[0]}_redacted.{name_parts[1]}"
        else:
            redacted_filename = f"{original_filename}_redacted"
        
        # Create storage paths for redacted documents
        # Keep versioned copies with timestamps for audit trail
        from datetime import datetime as dt_module
        timestamp = dt_module.utcnow().strftime("%Y%m%d_%H%M%S")
        
        redacted_storage_path = f"{document_id}_redacted.pdf"  # Latest version (updated each time)
        redacted_versioned_path = f"{document_id}_redacted_{timestamp}.pdf"  # Timestamped version (archived)
        
        # Upload/archive redacted file to storage (versioned copy for history)
        try:
            upload_versioned_response = supabase.storage.from_("documents").upload(
                redacted_versioned_path,
                redacted_bytes,
                file_options={"content-type": "application/pdf"}
            )
        except Exception:
            # Versioned copy is nice-to-have but not critical
            pass
        
        # Upload/overwrite latest redacted file to storage
        try:
            # First try to remove the latest file if it exists
            try:
                supabase.storage.from_("documents").remove([redacted_storage_path])
            except Exception:
                # File might not exist, that's fine
                pass
            
            # Now upload the latest redacted file
            upload_response = supabase.storage.from_("documents").upload(
                redacted_storage_path,
                redacted_bytes,
                file_options={"content-type": "application/pdf"}
            )
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to upload redacted document: {str(e)}"
            )
        
        if hasattr(upload_response, 'error') and upload_response.error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to upload redacted document: {upload_response.error}"
            )
        
        # Update document metadata
        processing_time_ms = int((time.time() - start_time) * 1000)
        
        updated_metadata = document.get("metadata", {})
        updated_metadata["redacted_storage_path"] = redacted_storage_path  # Latest version
        updated_metadata["redacted_storage_path_versioned"] = redacted_versioned_path  # Archived version with timestamp
        
        # Initialize redaction history if not present
        if "redaction_history" not in updated_metadata:
            updated_metadata["redaction_history"] = []
        
        # Add current redaction to history
        updated_metadata["redaction_history"].append({
            "timestamp": timestamp,
            "versioned_path": redacted_versioned_path,
            "approved_entity_count": len(request.approvedEntityIds),
            "custom_redaction_count": len(request.customRedactions),
            "total_redacted": stats["total_redacted"],
            "processing_time_ms": processing_time_ms
        })
        
        # Keep only last 10 versions in history
        if len(updated_metadata["redaction_history"]) > 10:
            updated_metadata["redaction_history"] = updated_metadata["redaction_history"][-10:]
        
        updated_metadata["redaction_stats"] = {
            "total_redacted": stats["total_redacted"],
            "total_pages": stats["total_pages"],
            "processed_pages": stats["processed_pages"],
            "failed_pages": stats["failed_pages"],
            "original_file_size": original_file_size,
            "redacted_file_size": redacted_file_size,
            "processing_time_ms": processing_time_ms,
            "approved_entity_count": len(request.approvedEntityIds),
            "custom_redaction_count": len(request.customRedactions),
            "redacted_at": datetime.utcnow().isoformat()
        }
        
        update_response = supabase.table("documents").update({
            "status": "processed",
            "metadata": updated_metadata,
            "updated_at": datetime.utcnow().isoformat()
        }).eq("id", document_id).execute()
        
        print(f"[Apply Redaction] Database update response: {update_response}")
        print(f"[Apply Redaction] Document status set to 'processed'")
        print(f"[Apply Redaction] Metadata saved with redacted_storage_path: {redacted_storage_path}")
        
        return ApplyRedactionResponse(
            success=True,
            message="Redaction applied successfully",
            redactedDocumentId=document_id,
            redactedStoragePath=redacted_storage_path,
            downloadUrl=f"/api/documents/{document_id}/download-redacted",
            stats=RedactionStatsModel(
                totalRedacted=stats["total_redacted"],
                totalPages=stats["total_pages"],
                processedPages=stats["processed_pages"],
                failedPages=stats["failed_pages"],
                originalFileSize=original_file_size,
                redactedFileSize=redacted_file_size,
                processingTimeMs=processing_time_ms
            )
        )
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error applying redaction: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to apply redaction: {str(e)}"
        )