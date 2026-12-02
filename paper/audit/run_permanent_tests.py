"""Capture the complete permanent suite's output and structured result."""
from pathlib import Path
import json
import subprocess
import sys
import time
import re

REV = Path(__file__).resolve().parents[1]
ROOT = REV.parents[2] / 'Project Data Verification/huawei_review/Logistics Planner'
if __name__ == '__main__':
    start = time.perf_counter()
    command = [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v']
    run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding='utf-8')
    output = run.stdout + '\n' + run.stderr
    folder = REV / 'audit/phase2'
    folder.mkdir(exist_ok=True)
    (folder / 'permanent_tests.log').write_text(output, encoding='utf-8')
    match = re.search(r'Ran (\d+) tests in ([\d.]+)s', output)
    result = {'command':command, 'working_directory':str(ROOT), 'exit_code':run.returncode,
              'tests':int(match[1]) if match else None, 'passed':run.returncode == 0 and '\nOK\n' in output,
              'elapsed_seconds':time.perf_counter()-start}
    (folder / 'permanent_tests.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))
    sys.exit(run.returncode)
