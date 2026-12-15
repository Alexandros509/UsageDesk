# UsageDesk 0.2.0-alpha.4 검증 기록

[이전 버전의 동시 표시와 Windows 검증 범위](verification-alpha3.md)도 참고하세요.

## 측정 조건

Windows에서 실제 계정 없이 README 예시 데이터, 한도 쌍 7개, 작업 표시줄 서비스 4개와 여섯 표시 모드를 사용했습니다. Qt offscreen에서 동일한 입력으로 UsagePane.render를 호출하고 지연 삭제 이벤트를 처리했습니다. 60회씩 7세트의 호출당 평균을 구한 뒤 중앙값을 비교했습니다. 비교 기준 f38c7ca는 alpha.3 이후 전체 바와 소형 화면 갱신 최적화를 이미 포함합니다.

| 반복 갱신 | f38c7ca | alpha.4 |
|---|---:|---:|
| 일반 보기 | 3.149 ms | 0.161 ms |
| 페이스 보기 | 3.068 ms | 0.164 ms |
| 일반 보기 Python 최대 추적 할당량, 100회 | 240,888 B | 62,187 B |
| 페이스 보기 Python 최대 추적 할당량, 100회 | 231,281 B | 68,182 B |

These timings cover repeated panel updates with unchanged synthetic data, including deferred Qt deletion. They exclude network requests, full-screen painting and startup. Python allocation peaks exclude native Qt memory. They do not measure whole-process CPU or RAM savings.

## 검사한 동작

- tests/test_usage_ui.py에서 주간 한도 100%와 99%, 초기화 시각 직전과 도달 시점, 메모 변경, 연결 해제 및 잔량 전환을 확인합니다.
- tests/test_compact.py에서 변경 없는 카드 재사용, 단일 클릭 신호, 페이스 그래프 시각, 계정 별칭 변경과 목록 비우기, 사용률 미제공, 인증 변경과 분 경계를 검사합니다.
- tests/test_structure.py에서 한도 규칙의 표준 라이브러리 의존성과 내부 모듈 순환 여부를 검사합니다.
- 기존 6개 개별 표시와 동시 표시의 패키지 시작·종료를 검사합니다. 실제 서비스별 인증 요청이나 모니터 물리 분리는 시험하지 않습니다.
