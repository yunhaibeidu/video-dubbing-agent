from fastapi import FastAPI

app = FastAPI(title="video-dubbing-agent")


@app.get("/health")
def health():
    return {"status": "ok"}