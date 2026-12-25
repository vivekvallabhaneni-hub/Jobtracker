"""Public endpoints. Logout is client-side: the client discards its token (use /me/sessions/revoke to cancel all tokens)."""
from __future__ import annotations

from fastapi import APIRouter, Response

from app.auth import service
from app.auth.schemas import (AuthResponse, ForgotPasswordRequest, GoogleLoginRequest, LoginRequest, MessageResponse,
                              ResendVerificationRequest, ResetPasswordRequest, SignupRequest, VerifyEmailRequest)
from app.db import DB

router = APIRouter(prefix="/api/v1/auth")


@router.post("/signup", status_code=202, response_model=MessageResponse)
def signup(req: SignupRequest, db: DB):
    """202 whether or not the email already had an account; the user must confirm their email before signing in."""
    service.signup(db, req)
    return MessageResponse(status="VERIFICATION_SENT")


@router.post("/verify-email", status_code=204)
def verify_email(req: VerifyEmailRequest, db: DB):
    service.verify_email(db, req.token)
    return Response(status_code=204)


@router.post("/resend-verification", status_code=202, response_model=MessageResponse)
def resend(req: ResendVerificationRequest, db: DB):
    service.resend_verification(db, req.email)
    return MessageResponse(status="VERIFICATION_SENT")


@router.post("/login", response_model=AuthResponse)
def login(req: LoginRequest, db: DB):
    return service.login(db, req.email, req.password)


@router.post("/google", response_model=AuthResponse)
def google(req: GoogleLoginRequest, db: DB):
    return service.login_with_google(db, req.id_token)


@router.post("/forgot-password", status_code=202)
def forgot_password(req: ForgotPasswordRequest, db: DB):
    service.request_password_reset(db, req.email)
    return Response(status_code=202)


@router.post("/reset-password", status_code=204)
def reset_password(req: ResetPasswordRequest, db: DB):
    service.reset_password(db, req.token, req.password)
    return Response(status_code=204)
