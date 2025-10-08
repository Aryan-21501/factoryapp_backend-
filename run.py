import uvicorn
import multiprocessing
import logging
import os

# Setup project directory and logging directory
project_dir = os.path.dirname(os.path.abspath(__file__))
log_dir = os.path.join(project_dir, "logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "uvicorn.log")

# Configure logging for Uvicorn
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(log_file),
        logging.StreamHandler()
    ]
)

if __name__ == "__main__":

    # Optimized for ~50-60 concurrent users on 4GB RAM
    workers = max(2, min(4, multiprocessing.cpu_count()))  # 2-4 workers based on CPU cores

    uvicorn.run(
        "main:app",
        host="192.168.0.110",  # Update host as required
        port=8080,
        workers=workers,  # Multiple workers to handle concurrency
        reload=False,  # Disable reload for production environment
        access_log=True,  # Enable access log for monitoring
        use_colors=False,  # Disable colors for less console overhead
        limit_concurrency=60,  # Limit to 60 concurrent connections
        limit_max_requests=1000,  # Worker restarts after 1000 requests to prevent memory leaks
        timeout_keep_alive=30  # Keep connections alive for 30 seconds
    )
