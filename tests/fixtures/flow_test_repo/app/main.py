"""
FastAPI app entry point.
"""
from fastapi import FastAPI
from app.controllers.auth import router as auth_router

app = FastAPI()
app.include_router(auth_router)