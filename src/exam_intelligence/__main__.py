"""Run the Exam Intelligence API on loopback for local integrations."""
import os

import uvicorn


if __name__ == "__main__":
    uvicorn.run(
        "exam_intelligence.api:app",
        host="127.0.0.1",
        port=int(os.environ.get("EI_PORT", "8000")),
        reload=False,
    )
