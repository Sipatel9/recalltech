"""Cloud entry point: the normal RecallTech app plus the built React app.

Run in the cloud with:  uvicorn cloud_main:app
Locally nothing changes: keep using  uvicorn main:app --reload
"""
from cloud_frontend import wrap_app
from main import app as backend_app

app = wrap_app(backend_app)
