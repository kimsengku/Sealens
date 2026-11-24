import sys
from pathlib import Path

# 저장소 루트(ml 패키지)를 import 경로에 추가. 로컬: sealens/, docker: /srv
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
