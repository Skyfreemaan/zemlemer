"""Non-publishing cloud diagnostics using the same interpreter as the daily job."""
from pathlib import Path
import subprocess,sys,tempfile,os
root=Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory() as env:
    python=str(Path(env)/'bin/python')
    subprocess.run([sys.executable,'-m','venv',env],check=True)
    subprocess.run([python,'-m','pip','install','--only-binary=:all:','--disable-pip-version-check','-q','-r',str(root/'work/cloud/requirements.txt')],check=True)
    subprocess.run([python,'-m','unittest','discover','-s',str(root/'work/cloud'),'-v'],check=True)
    subprocess.run([python,str(root/'work/cloud/inspect_sources.py')],check=True,timeout=290)
