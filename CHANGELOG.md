# UsageDesk 변경 기록

## 0.1.0a34

[이전 공개 버전과 비교](https://github.com/Alexandros509/UsageDesk/compare/v0.1.0a31...v0.1.0a34)

### 업데이트

- 기존 알파 태그와 SemVer 2.0 형식을 함께 인식합니다. 다음 개발 주기의 첫 공개 태그는 `v0.2.0-alpha.1`입니다.
- 정식 버전은 시험판을 건너뜁니다. 빌드 메타데이터만 다른 경우 업데이트를 반복 안내하지 않습니다.
- a29~a31 사용자는 먼저 a34로 업데이트하세요. 이전 버전에서 안내가 나오지 않으면 GitHub Releases에서 직접 내려받으세요.

### 추가 및 변경

- 로컬 빌드 a32와 a33의 변경을 포함합니다. 플로팅 버튼의 중앙과 호에서 각각 전체 서비스와 개별 서비스 한도를 미리 볼 수 있습니다. 펼침 방식과 서비스별 작업 표시줄 버튼을 별도로 설정할 수 있습니다.
- 플로팅과 작업 표시줄에서 Gemini는 Antigravity의 Gemini 한도, Grok은 Cursor의 주간 한도를 표시합니다. 기존 CLI 연결은 유지됩니다.
- 파일, 폴더, 웹 링크를 등록할 수 있습니다. 폴더는 파일 탐색기로 열립니다.
- 설정 메뉴를 접을 수 있습니다. 단축키 설정이 없으면 Ctrl+Alt+B, U, P, R을 각각 바 전환, 사용량, 프로그램, 새로고침에 할당합니다. 기존 설정은 유지됩니다.
- 실행 중인 동일 버전 폴더에 빌드하기 전에 실행 파일의 잠금을 검사합니다.

### 설치 및 호환성

- Windows x64 미서명 시험판입니다. 기존 앱을 종료하고 새 폴더에 ZIP 전체를 풀어 실행하세요.
- 폴더 항목을 추가하면 a31 이하에서는 프로그램 목록을 읽지 못합니다. 업데이트 전에 설정을 백업하고 구버전으로 돌아가기 전에 폴더 항목을 제거하세요.
- 작업 표시줄은 Windows 기본 버튼을 사용합니다. 트레이 왼쪽 밀착 모드는 디자인 검토 중입니다.

## 이전 공개 릴리스

- [0.1.0a31](https://github.com/Alexandros509/UsageDesk/releases/tag/v0.1.0a31)　미니바와 캡슐의 모서리, 팝업, 아이콘 및 수치 정렬 개선
- [0.1.0a30](https://github.com/Alexandros509/UsageDesk/releases/tag/v0.1.0a30)　미니 도킹바, 집중 캡슐, 트레이 한 칸 및 서비스별 작업 표시줄 버튼 추가
- [0.1.0a29](https://github.com/Alexandros509/UsageDesk/releases/tag/v0.1.0a29)　알파 릴리스 업데이트 감지 수정
- [0.1.0a28](https://github.com/Alexandros509/UsageDesk/releases/tag/v0.1.0a28)　UsageDesk의 Antigravity 조회 중 자동 업데이터 창 깜빡임 방지
