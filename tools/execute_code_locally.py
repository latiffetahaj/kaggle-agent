from langchain.tools import tool
from langsmith import traceable
import subprocess
import tempfile
import os

DOCKER_IMAGE = os.getenv("SANDBOX_DOCKER_IMAGE", "kaggle-sandbox")
DATASETS_DIR = os.path.abspath(os.getenv("DATASETS_DIR", "./sandbox/datasets"))
GRAPHS_DIR = os.path.abspath(os.getenv("GRAPHS_DIR", "./sandbox/graphs"))
# temp code files must live under the Colima-shared mount (sandbox/), not the
CODE_TMP_DIR = os.path.abspath(os.getenv("CODE_TMP_DIR", "./sandbox/tmp_code"))


@tool
@traceable(name="execute_python_code_local")
def execute_python_code_locally(code: str) -> dict:
    """
    Executes Python code inside an isolated, network-disabled Docker
    container (image built from sandbox/Dockerfile). Code can read
    downloaded datasets from ./datasets and write graphs to ./graphs;
    everything else on the host is inaccessible.
    Returns:
    {
        "status": "success" or "error",
        "output": str,
        "error_name": Optional[str],
        "error_value": Optional[str]
    }
    """
    os.makedirs(DATASETS_DIR, exist_ok=True)
    os.makedirs(GRAPHS_DIR, exist_ok=True)
    os.makedirs(CODE_TMP_DIR, exist_ok=True)

    tmp_file_path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, dir=CODE_TMP_DIR) as tmp_file:
            tmp_file.write(code)
            tmp_file_path = tmp_file.name

        result = subprocess.run(
            [
                "docker", "run", "--rm",
                "--network=none",
                "--read-only",
                "--tmpfs", "/tmp",
                "-e", "MPLCONFIGDIR=/tmp/mplconfig",
                "-w", "/work",
                "-v", f"{tmp_file_path}:/work/script.py:ro",
                "-v", f"{DATASETS_DIR}:/work/datasets:ro",
                "-v", f"{GRAPHS_DIR}:/work/graphs",
                DOCKER_IMAGE, "python", "/work/script.py",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )

        output = ""
        if result.stdout:
            output += "STDOUT:\n" + result.stdout
        if result.stderr:
            output += "STDERR:\n" + result.stderr

        if result.returncode != 0:
            return {
                "status": "error",
                "output": output,
                "error_name": "PythonExecutionError",
                "error_value": f"Return code {result.returncode}"
            }

        return {"status": "success", "output": output or "Code executed successfully but produced no output."}

    except subprocess.TimeoutExpired:
        return {"status": "error", "output": "Execution timed out after 60s", "error_name": "TimeoutExpired", "error_value": "60s"}
    except Exception as e:
        return {"status": "error", "output": f"Error executing code: {e}", "error_name": type(e).__name__, "error_value": str(e)}
    finally:
        if tmp_file_path and os.path.exists(tmp_file_path):
            os.unlink(tmp_file_path)
