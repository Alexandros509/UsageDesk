[**한국어**](README.md) | [English](README.en.md)

<div align="center">

<img src="src/usagedesk/assets/usagedesk-icon.png" width="88" alt="UsageDesk 아이콘" />

# UsageDesk

**AI 사용 한도와 자주 여는 프로그램·파일을, Windows 바 하나에.**<br/>
**4개 AI 서비스 통합 모니터링 · 페이스 그래프 & 알림 · 프로그램·폴더·웹 링크 실행기**

*Claude · Codex · Antigravity · Grok의 사용량과 초기화 시각을 도형 코딩 게이지와 페이스 그래프로 확인하고, 자주 쓰는 앱·문서·웹 링크를 같은 Windows 바에서 즉시 여는 독립 데스크톱 유틸리티입니다.*

<p>
  <img src="https://img.shields.io/badge/Version-0.2.0--beta.22-0969da?style=flat-square" alt="Version" />
  <img src="https://img.shields.io/badge/License-MIT-16a34a?style=flat-square" alt="License" />
  <img src="https://img.shields.io/badge/Platform-Windows%2011%20x64-0078d4?style=flat-square" alt="Windows 11 x64" />
  <img src="https://img.shields.io/badge/Tests-pytest%20640%20passed-16a34a?style=flat-square" alt="Tests" />
  <img src="https://img.shields.io/badge/Lint-Ruff%200%20errors-059669?style=flat-square" alt="Lint" />
  <img src="https://img.shields.io/badge/UI-Korean%20%2F%20English-6366f1?style=flat-square" alt="i18n" />
</p>
<p>
  <img src="https://img.shields.io/badge/Python-3.13-3776ab?style=flat-square" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/PySide6-Qt%206-41cd52?style=flat-square" alt="PySide6" />
  <img src="https://img.shields.io/badge/HTTP-httpx-0ea5e9?style=flat-square" alt="httpx" />
  <img src="https://img.shields.io/badge/Security-Windows%20DPAPI-7c3aed?style=flat-square" alt="Windows DPAPI" />
  <img src="https://img.shields.io/badge/Docking-Windows%20AppBar-0f172a?style=flat-square" alt="Windows AppBar" />
  <img src="https://img.shields.io/badge/Package-uv%20%2F%20PyInstaller-d97706?style=flat-square" alt="uv and PyInstaller" />
</p>

<p>
  <a href="#-시작하기--서비스-매트릭스--포터블-빌드">
    <img src="https://img.shields.io/badge/⚡_소스_빠른_시작-setup.ps1_·_run.cmd-0078d4?style=for-the-badge" alt="소스 빠른 시작" />
  </a>
  <a href="#-시작하기--서비스-매트릭스--포터블-빌드">
    <img src="https://img.shields.io/badge/📦_포터블_EXE_빌드-build.ps1_(x64)-0f172a?style=for-the-badge" alt="포터블 EXE 빌드" />
  </a>
  <a href="DISTRIBUTION.md">
    <img src="https://img.shields.io/badge/🛡️_배포·라이선스_안내-SHA256_·_MIT-374151?style=for-the-badge" alt="배포 및 라이선스 안내" />
  </a>
</p>

<sub>Windows 11 x64 · 설치형 EXE · 포터블 ZIP · Python 3.13 + uv &nbsp;·&nbsp; <a href="#-개인정보--로컬-저장-및-보안-정책">로그인 정보 미저장 · 텔레메트리 없음</a></sub>

**[beta.22 설치형 EXE 다운로드](https://github.com/Alexandros509/UsageDesk/releases/download/v0.2.0-beta.22/UsageDesk-0.2.0-beta.22-Setup.exe)** · [설치 파일 SHA-256](https://github.com/Alexandros509/UsageDesk/releases/download/v0.2.0-beta.22/UsageDesk-0.2.0-beta.22-Setup.exe.sha256) · [포터블 ZIP](https://github.com/Alexandros509/UsageDesk/releases/download/v0.2.0-beta.22/UsageDesk-0.2.0-beta.22-windows-x64.zip)

<p>
  <a href="#-프로젝트-배경--비교--적합성">배경·비교</a> ·
  <a href="#-주요-기능-쇼케이스">주요 기능</a> ·
  <a href="#️-아키텍처--powered-by">아키텍처</a> ·
  <a href="#-갱신-탄력성--계정-연결-원리">갱신·인증</a> ·
  <a href="#-시작하기--서비스-매트릭스--포터블-빌드">시작·빌드</a> ·
  <a href="#️-단축키--바-조작--로컬-설정">단축키·설정</a> ·
  <a href="#-자동-검증-현황--핵심-기술-결정">검증 현황</a> ·
  <a href="#-자주-묻는-질문-faq">FAQ</a> ·
  <a href="#-개인정보--로컬-저장-및-보안-정책">보안</a> ·
  <a href="#-주요-문서-인덱스">문서</a> ·
  <a href="#️-라이선스--참고-프로젝트">라이선스</a>
</p>

</div>

> [!IMPORTANT]
> **독립 오픈소스 Windows 앱 · 로컬 직접 조회 안내**<br/>
> UsageDesk는 [Usage4Claude](https://github.com/f-is-h/Usage4Claude)(MIT)에서 영감을 받아 Python/Qt로 작성한 독립 Windows 앱이며, 원본의 공식 Windows 포트나 Anthropic·OpenAI·Google·xAI와의 제휴 제품이 아닙니다. 사용량은 각 서비스의 공식 프로그램이 PC에서 내주는 값만 읽으며, UsageDesk는 로그인 토큰이나 쿠키를 읽거나 저장하지 않습니다. 별도의 수집 서버나 텔레메트리도 없습니다.

<div align="center">

![어두운 테마의 UsageDesk 바](docs/images/toolbar-dark.png)

![서비스 이름을 숨긴 아이콘 중심 UsageDesk 바](docs/images/toolbar-icons.png)

<sub>화면은 격리된 폴더에서 실제 앱 위젯을 <strong>예시 데이터</strong>로 렌더링한 이미지입니다. 실제 계정 사용량·개인 경로·인증정보를 포함하지 않으며, 비율은 잔량 모드 기준입니다.</sub>

</div>

---

[변경 기록](CHANGELOG.md) · [최신 공개 시험판 0.2.0-beta.22](https://github.com/Alexandros509/UsageDesk/releases/tag/v0.2.0-beta.22) · [a34](https://github.com/Alexandros509/UsageDesk/releases/tag/v0.1.0a34)

### beta.22 계정별 표시와 사용량 분석

- **사용량·계정 → 계정 관리 · 추가 → 계정별 배치 · 대표 계정**에서 전체 바, 집중 캡슐, 트레이, 플로팅, 작업 표시줄에 표시할 계정을 고릅니다. 기존 서비스 필터도 적용됩니다. 대표 계정은 직접 지정하거나 잔량 최대, 주간 잔량 최대, 최근 사용량 증가로 선택하세요. 전환 간격과 최소 격차로 잦은 전환을 줄일 수 있습니다.
- **사용량 분석**에서 현재 주기·7일·30일을 비교하세요. 실선은 관측 잔량, 점선은 선택한 속도와 소비 강도(0.5~2배)를 적용한 추정치입니다. 10분~3시간 비교표와 전체 계정 표는 각각 원래 관측 속도와 최근 1시간 기준입니다. 초기화 전 소진 알림은 선택 사항입니다.
- 요일·시간대별 증가 피크를 표시합니다. 같은 서비스에서 최근 30분 안에 조회한 정상 계정 중 실효 잔량이 더 많은 계정을 추천합니다. 같은 시간대의 과거 표본 3개부터 개인별 시간당 예측을 표시합니다. 과거 시점까지의 자료로 다음 구간을 예측한 평균 절대 오차를 함께 표시합니다. 자료가 부족하거나 초기화 시각을 모르면 일부 값은 비워 둡니다.
- 앱 데이터 폴더의 **usage-history.sqlite3**에 계정별 한도·시간·비율과 가능한 경우 계정 식별값의 해시를 로컬 저장합니다. 이 파일은 암호화되지 않습니다. 활성 기록은 조회 시 최근 35일로 정리합니다. 연결 해제 시 삭제하거나 보존할 수 있습니다. 보존 기록은 분석창에서 직접 삭제할 때까지 남습니다. CLI 계정 전환을 구별할 수 없는 서비스는 계정마다 별도 프로필을 사용하세요.

![UsageDesk Analytics](docs/images/analytics.png)

### beta.17 다중 계정 관리

- **사용량·계정 → 계정 관리 · 추가**에서 서비스별 프로필을 만들고 각 CLI 로그인 창에서 연결하세요. 별칭, 색상, 순서, 일시 정지, 대표 지정을 지원합니다. 이 버전의 추가 계정 잔량은 계정 관리에서 확인하세요.
- 추가 프로필은 기존 로그인과 별도 폴더를 사용합니다. Gemini와 Grok은 실험적이며 실제 복수 계정의 인증 갱신은 미검증입니다. CLI가 인증 정보를 파일에 저장할 수 있습니다. 연결 해제 후에도 해당 폴더는 유지됩니다.
- Codex가 식별값을 반환하면 중복 조회를 중단합니다. 다른 서비스에서는 같은 계정을 두 번 연결하지 마세요.

![UsageDesk](docs/images/profiles.png)

### beta.16 Gemini 자동 조회 시 Google 로그인 팝업 수정

- Gemini 잔량은 Antigravity CLI의 `agy usage --json`으로 조회합니다. 로그인이 필요하면 자동 조회를 멈춥니다. **사용량·계정**에서 Antigravity 연결 창을 열고 로그인한 뒤 다시 연결하세요.
- 절전 복귀 알림을 한 번으로 묶고 10초 뒤에 조회합니다. 네트워크에 연결되지 않으면 CLI를 실행하지 않고 마지막 성공 수치를 이전 데이터로 표시합니다.
- `agy usage`를 지원하지 않는 구버전은 CLI 업데이트를 안내합니다. 이미 연결한 계정과 실행 경로는 그대로 유지합니다.

### beta.15 아이콘 정렬과 Windows 자동 실행

- 작업 표시줄, 트레이, 집중 캡슐, 플로팅 버튼을 펼쳤을 때 로고와 이중 링이 같은 중심을 사용합니다. Gemini 별을 키우고 Codex 로고 크기를 조정했습니다. 전체 바의 로고 위치도 보정했습니다.
- **환경 설정 → 일반·업데이트 → 시작 옵션**을 맨 위로 옮겼습니다. **Windows 로그인 시 UsageDesk 자동 실행**을 켜거나 끄면 바로 적용됩니다. 기존 선택은 유지됩니다.

### beta.14 첫 연결과 Codex 자동 탐지

- **사용량·계정**에서 미연결 서비스 이름이나 **연결하기**를 누르면 바로 연결 창이 열립니다. 이미 연결했다면 서비스 이름을 눌러 상세 한도를 확인하세요.
- Codex는 PATH와 일반 설치 위치 외에 Windows에 등록된 데스크톱 앱의 내장 CLI도 찾습니다. Store 업데이트로 저장한 내장 CLI 경로가 사라지면 다음 조회 때 다시 찾습니다.
- 실행 파일을 찾지 못하면 설치 안내와 **다시 찾기**가 표시됩니다. 설치 후 창을 닫지 않고 다시 검색하세요. 파일을 찾은 뒤에는 **현재 CLI 계정 연결**을 누르세요. 필요한 경우 먼저 **Codex CLI 로그인 열기**에서 로그인하세요.

![첫 연결 화면](docs/images/connect-start.png)

| Codex CLI를 찾지 못했을 때 | 실행 파일을 찾았을 때 |
|---|---|
| ![설치 안내와 다시 찾기](docs/images/codex-missing.png) | ![현재 계정 연결](docs/images/codex-connect.png) |

### beta.13 Claude 조회 수정과 Grok 복원

- **Claude**: beta.12의 상태 줄 방식은 터미널에서 실행한 Claude Code에서만 값을 받아, 데스크톱 앱만 쓰면 사용량이 나오지 않았습니다. 이제 공식 Claude Code의 `/usage` 결과를 갱신 주기마다 읽습니다. 터미널용과 데스크톱 앱에 포함된 Claude Code를 모두 찾으며, 조회에 모델을 호출하지 않습니다. 모델별 한도도 다시 표시합니다.
- **상태 줄 복원**: beta.12에서 Claude를 연결했다면 첫 실행 때 원래 상태 줄 설정으로 되돌리고 새 방식으로 전환합니다. 다시 연결할 필요가 없습니다.
- **Grok**: 설치된 공식 Grok CLI에서 계정 한도를 조회합니다. 로그인과 토큰 갱신은 CLI가 맡고 UsageDesk는 토큰을 읽지 않습니다. 사용량 탭에서 다시 연결하세요.
- **바뀔 수 있는 부분**: Claude의 `usage_report` 형식은 공식 문서에 실험적 기능으로 적혀 있고, Grok의 조회 항목은 xAI 사용 안내서에 없습니다. 프로그램 업데이트로 조회가 멈출 수 있으며, 그때는 수치를 추정하지 않고 오류를 표시합니다.
- **Cursor**는 계속 공식 페이지에서 확인합니다. 이전의 Grok Bot 조회는 Cursor 웹 세션 토큰을 쓰는 방식이라 되살리지 않았습니다.

### beta.11 업데이트 확인

- 설치형과 포터블은 로그인 없이 GitHub Latest의 서명된 `channels.json`을 읽습니다. 버전 확인에 GitHub REST API의 비로그인 요청 한도를 사용하지 않습니다.
- **일반·업데이트 → 시험판도 받기**를 끄면 정식 버전만 확인합니다. 켜면 정식과 시험판 중 더 높은 버전을 고릅니다. GitHub에서 베타가 Latest로 표시돼도 정식 채널에는 포함되지 않습니다.
- 검증한 목록은 실행 중 5분간 재사용합니다. 이때 채널을 바꾸면 같은 목록에서 다시 선택합니다. 요청 제한에 걸리면 로컬 시각으로 재시도 시간을 표시하고 그때까지 요청을 멈춥니다. 서버가 시간을 알려주지 않으면 1분 후 재시도할 수 있습니다.
- 연결 문제, HTTP 오류, 서명 검증 실패를 구분합니다. 목록 검증에 실패하면 업데이트를 제안하지 않습니다. 다운로드와 설치 단계의 기존 서명·해시 검사도 유지합니다.

beta.10 이하에서 기존 검사기가 요청 한도에 걸리면 위 설치 파일이나 포터블 ZIP으로 업데이트하세요. 개발용 소스 실행은 기존 REST API를 사용합니다.

<details><summary>요청 제한 안내 예시 보기</summary>

![요청 제한 시 재시도 안내 예시](docs/images/update-limit.png)

</details>

### beta.10 테마 전환과 실시간 미리보기

- 설정창 왼쪽 아래에서 **시스템 · 라이트 · 다크**를 선택하면 즉시 적용되고 다음 실행에도 유지됩니다.
- 전체 배치와 다섯 가지 표시 모드의 미리보기, 플로팅 버튼의 상세 정보, 작업 표시줄 미리보기와 툴팁도 테마에 맞춰 바뀝니다.
- 바에 별도 테마를 지정했다면 미리보기도 그 색을 유지합니다. 앱과 맞추려면 **전체 바 → 화면 모드 → 앱 테마 따르기**를 선택하세요.
- 사이드바의 **사용량 바 표시** 버튼을 없앴습니다. 트레이 아이콘 우클릭 메뉴나 바 표시 전환 단축키로 다시 열 수 있습니다.

| 라이트 | 다크 |
|---|---|
| ![라이트 서비스 배치](docs/images/service-layout.png) | ![다크 서비스 배치](docs/images/service-layout-dark.png) |

### beta.9 설정 화면

- **사용량·계정**에서 Claude, Codex, Gemini, Grok의 5시간·주간 수치와 초기화까지 남은 시간을 비교합니다. 서비스 이름을 누르면 해당 계정의 상세 한도와 연결 관리가 열립니다. 제공되지 않는 한도는 —로 표시합니다.
- **서비스 배치** 열의 숫자를 누르면 배치표로 이동합니다. 다섯 모드를 함께 켜거나 개별로 선택하고 기본 모드를 지정할 수 있습니다. 전체 배치는 같은 화면에서 확인하고 모드별 설정에서는 해당 미리보기만 봅니다.
- **연결 진단**에서 색상으로 표시 모드를 구분하고 버튼으로 해당 설정을 엽니다. **그래프·시간**은 넓은 창에서 설정과 미리보기를 나란히 보여줍니다.
- 프로그램·파일·폴더·웹 링크를 모아 둔 메뉴 이름을 **바로가기**로 변경했습니다. 기존 등록 항목은 유지됩니다.

![사용량과 계정 상세](docs/images/accounts.png)

![그래프와 시간 설정](docs/images/graph-settings.png)

### beta.8 주간 링 개선

작업 표시줄에서 7d 잔량이 25%를 지날 때 보라색 호 끝이 오른쪽으로 튀어나와 보이던 문제를 수정했습니다. 이제 원의 윤곽을 유지하면서 진행 색만 바뀝니다. 트레이, 집중 캡슐, 플로팅 버튼, 전체 바의 원형 표시에도 적용했습니다.

[수정 전후 비교 · 24~28% 구간과 모드별 확대](docs/images/ring-comparison.png)

### beta.7 사용량 표시와 설정

- **화면과 실행 → 서비스 배치**에서 모드별로 서비스와 5h·7d 표시 여부를 고릅니다. 트레이 한 칸은 펼친 목록까지, 작업 표시줄은 선택한 방식만 미리 볼 수 있습니다. 연결 전에는 예시를 보여줍니다.
- **기본 한도 표시**를 누르면 선택에서 빠진 한도를 다시 표시할 수 있습니다. 사용률 미제공, 조회 실패, 재연결이 필요한 경우를 구분하고 Codex 크레딧을 사용률 대신 표시하지 않습니다.
- 설정 메뉴를 여러 개 열어 두고 검색할 수 있습니다. 펼친 상태와 스크롤 위치를 기억하며 우클릭으로 모두 펼치거나 접을 수 있습니다.

![트레이 펼침 미리보기](docs/images/tray-settings.png)

### beta.6 사용량 정렬 개선

작업 표시줄 툴팁과 기본 버튼 미리보기에서 퍼센트와 초기화 시간의 오른쪽 끝을 각각 맞췄습니다. 초기화 시간은 오른쪽 테두리에서 14px 떨어져 있습니다. 트레이와 서비스 상세 창에서는 5h와 7d 사이에 구분선을 넣고 각 열의 수치와 시간을 맞췄습니다. 기존 창 너비는 유지했습니다.

| 트레이 왼쪽 밀착 툴팁 | 작업 표시줄 기본 미리보기 | 트레이 팝업 |
| --- | --- | --- |
| ![밀착 툴팁](docs/images/strip-hover.png) | ![기본 미리보기](docs/images/button-preview.png) | ![기간별 사용량](docs/images/quota-popup.png) |

### Windows 설치와 자체 업데이트

처음 사용한다면 설치형 EXE를 실행하세요. 관리자 권한 없이 현재 사용자 계정에 설치되며 설치 위치와 바탕 화면 바로가기 생성을 선택할 수 있습니다. 기본 실행 경로는 `%LOCALAPPDATA%\Programs\UsageDesk\app\UsageDesk.exe`입니다. 시작 메뉴에서 실행하고 Windows **설정 → 앱 → 설치된 앱**에서 제거할 수 있습니다. 제거해도 사용자 설정은 남습니다.

포터블에서 설치형으로 옮길 때는 기존 앱을 트레이에서 종료하고 별도 폴더에 설치하세요. 기본 설정은 그대로 사용합니다. 작업 표시줄에 기존 경로를 고정했다면 새 시작 메뉴 항목을 다시 고정하세요. 두 배포판 모두 앱에서 자체 업데이트할 수 있으며 업데이트마다 설치 파일을 다시 받을 필요가 없습니다.

**beta.5부터 beta.17까지의 사용자**는 **일반·업데이트 → 시험판도 받기 → 업데이트 확인 → 다운로드 및 검증 → 업데이트 및 재시작**을 선택하세요. 자동 다운로드가 켜져 있다면 검증이 끝난 뒤 재시작만 승인하면 됩니다.

**beta.4 이하에서는 이번에 한 번 직접 설치하세요.** 트레이에서 종료하고 실행 폴더를 백업한 뒤, Windows x64 ZIP의 `UsageDesk` 폴더 전체를 기존 경로에 넣고 `UsageDesk.exe`를 실행하세요. 작업 표시줄 고정 경로를 유지할 수 있습니다.

- **일반·업데이트 → 업데이트 확인**에서 다음 버전의 변경 내역을 읽고 다운로드할 수 있습니다. 진행 중 취소하거나 검증 후 설치를 미룰 수 있습니다. **업데이트 및 재시작**을 승인해야 교체됩니다.
- 시작 시 확인과 24시간마다 확인, 시험판 포함이 기본입니다. 자동 다운로드는 기본으로 꺼져 있습니다. 자동 확인을 원치 않으면 두 확인 옵션을 모두 끄세요.
- 업데이트 프로그램이 ECDSA P-256 서명과 ZIP 크기·SHA-256을 검사합니다. 새 앱이 시작에 실패하면 이전 실행 폴더로 복구합니다. Windows 실행 파일 자체는 Authenticode 미서명입니다.
- 트레이 왼쪽 밀착 툴팁은 기본 190px, 작업 표시줄 미리보기는 280px로 줄였습니다. 초기화 문구가 길면 넓어집니다. 트레이 팝업은 320px, 작업 표시줄 상세 창은 330px입니다.

앱 전용 폴더와 그 상위 폴더에 쓰기 권한이 필요합니다. `UsageDeskUpdater.exe`를 앱 옆에 두세요. 업데이트에는 Windows .NET Framework 4.8을 사용합니다. 이전 실행 폴더는 같은 위치에 `.previous` 접미사를 붙여 한 개 보관합니다. 설정은 `%LOCALAPPDATA%\UsageDesk`에 유지하고 최상위 JSON·INI 사본을 `updates\previous-settings`에 둡니다. 소스 실행 환경에서는 GitHub 릴리스 페이지를 열 수 있습니다. 검증 실패 시 설치하지 않습니다.

![예시 데이터로 표시한 업데이트 진행률](docs/images/update-settings.png)

**로컬 빌드** · `dist\current\UsageDesk.exe`를 작업 표시줄에 한 번 고정하세요. `build.ps1`은 개별 5개와 동시 표시 1개의 실행 검사 후 이 경로를 갱신하고 이전 사본을 dist에 보관합니다. 실행 중이면 종료 후 `.\.venv\Scripts\python.exe scripts/promote_build.py`를 실행하세요. 서비스별 버튼은 앱 실행 중에만 표시됩니다.

[동작 확인표](docs/verification-beta2.md) · **화면과 실행 → 작업 표시줄**에서 다른 표시 방식과 함께 켜거나 작업 표시줄만 사용할 수 있습니다. Windows 기본 버튼은 운영체제의 정렬과 미리보기를 따릅니다. **트레이 왼쪽 밀착**은 주 화면에 별도 창으로 표시합니다. 크기·아이콘 간격·트레이 간격·자동 숨김·전체 화면 동작을 설정할 수 있습니다. 여백이 부족하면 작업 표시줄 위로 이동합니다. Explorer 버전과 작업 표시줄 변경 도구에 따라 여백 추정에 차이가 있을 수 있습니다. 마우스를 올려 한도를 확인하고 클릭해 상세 정보를 엽니다.

**beta.2**부터 설정 창을 최소화해도 밀착 아이콘이 남습니다. Windows 작업 표시줄이 아이콘을 덮으면 포커스를 옮기지 않고 다시 표시합니다. 공간이 좁을 때는 [Windows 작업 표시줄 설정](https://support.microsoft.com/ko-kr/windows/experience/personalization/customize-the-taskbar-in-windows)에서 아이콘을 **왼쪽**으로 정렬하고 검색을 **검색 아이콘만** 또는 **숨기기**로 바꿀 수 있습니다. UsageDesk에서는 **아이콘 사이** 간격을 줄이고 **공간 부족 시 → 아이콘 축소 후 위로**를 선택하세요. Windows가 밀착 아이콘 전용 공간을 예약하지는 않습니다.

**여러 화면 함께 쓰기** · **화면과 실행 → 전체 바** 등 표시 설정에서 미리보기 아래 **동시에 표시** 항목을 여러 개 체크하고 **저장**하세요. 선택 개수가 3/5처럼 표시됩니다. 왼쪽 메뉴는 편집할 화면을 고릅니다. 기본 표시 방식을 바꿔도 다른 체크는 유지됩니다. **서비스 배치**에서는 선택한 모드들을 함께 미리 볼 수 있습니다. 전부 끄면 트레이 메뉴에서 다시 설정할 수 있습니다.

전체 바, 집중 캡슐, 플로팅 버튼을 드래그하면 각각 위치를 기억합니다. 캡슐의 아래쪽 화살표로 캡슐만 접을 수 있습니다. Windows가 트레이와 기본 작업 표시줄 버튼의 순서를 관리합니다. 밀착 모드는 주 화면의 트레이를 기준으로 간격을 기억합니다.

세 대분류 아래 14개 메뉴가 있습니다. **설정 검색과 변경만 보기**로 항목을 찾고 저장 전 차이를 확인하세요. 접이식 메뉴와 서비스 배치표에서 세 방향, 플로팅 및 작업 표시줄 대상을 따로 선택합니다. 실시간 미리보기에서는 화면의 아홉 위치에서 펼침을 확인하거나 앱이 많은 상황·자동 숨김·전체 화면을 시험할 수 있습니다. 좁은 창에서는 전체 바 미리보기를 여러 줄로 나누며, 높이가 부족하면 세로로 스크롤할 수 있습니다. 미리보기 조작은 실행 중인 바를 옮기지 않습니다.

## 📌 프로젝트 배경 · 비교 · 적합성

AI 코딩·리서치 작업을 하다 보면 Claude, Codex, Antigravity, Grok의 5시간·주간 한도가 각각 언제 차고 언제 초기화되는지 매번 브라우저 탭을 열어 확인해야 합니다. **UsageDesk**는 이 번거로움을 없애고 Windows 데스크톱 작업 흐름에 자연스럽게 녹아들도록 설계되었습니다.

- **한 줄 바**에서 Claude, Codex, Gemini, Grok의 한도와 초기화 시간을 비교합니다.
- **시각적 인지 속도 최적화**: 한도 유형별 도형 코딩(5h 원형 · 7d 점선 원형 · 모델별 둥근 사각형 · 추가 사용량 깎인 사각형 · Codex 크레딧 육각형), 사용률 기준 3단계 위험 색상, 1클릭 사용량/잔량 스프링 전환, 주간 페이스 그래프를 제공합니다.
- **갱신 탄력성**: 스마트 자동 갱신(1분 → 3/5/10분), 초기화 직후 `+1/+10/+30초` 정밀 확인, Windows 절전 복귀 자동 갱신, 지수 백오프까지 코어에 내장했습니다.
- **사용량 바 + 프로그램·폴더·웹 링크 실행기 통합**: 자주 여는 EXE·스크립트·HTML·PDF·폴더·웹 링크를 같은 바에 올려두고, 떠 있는 바 / 상·하단 AppBar 고정 / 트레이 전용 및 다중 모니터 이동·복원을 자유롭게 전환합니다.
- **플로팅 버튼**은 화면과 실행에서 선택합니다. 서비스 배치에서 세 방향과 표시할 서비스를 설정하세요. 화면 중앙에서 부채꼴은 위쪽으로 펼쳐지며 아이콘을 60도 간격으로 배치합니다. 중앙에 마우스를 올리면 전체, 호에 올리면 한 서비스가 보입니다. 클릭하면 펼쳐지고 Esc로 접힙니다. 작업 표시줄만 표시하려면 **동시에 표시**에서 작업 표시줄만 체크하세요. 트레이 왼쪽 밀착 아이콘에 마우스를 올리면 한도와 초기화 시간이 나타나고 벗어나면 사라집니다. Gemini는 Antigravity의 Gemini 한도만 표시합니다.
- **공간을 아끼는 표시 방식**: **화면과 실행 → 서비스 배치 → 동시에 표시**에서 원하는 조합을 고릅니다. 이중 링은 안쪽이 5h, 바깥 4분할이 주간이며, 제공되지 않는 기간은 `—`로 표시합니다. 집중 캡슐은 5h와 7d의 비율과 초기화까지 남은 시간을 나란히 보여줍니다. 오른쪽 화살표로 서비스를 바꾸고 아래쪽 화살표로 캡슐만 접습니다. 트레이 아이콘을 클릭하거나 우클릭 메뉴에서 **집중 캡슐 다시 표시**를 선택하면 복원됩니다. Windows 기본 버튼은 서비스마다 별도 창 버튼과 갱신되는 링 아이콘을 표시하며, 클릭하면 해당 서비스 상세 창이 열립니다. 버튼 간격은 Windows 설정을 따르고 별도 고정은 지원하지 않습니다. 프로그램·CPU 영역은 기존 전체 바에서 사용합니다.

### 기존 확인 방식과 무엇이 다른가요?

| 비교 항목 | 브라우저 대시보드 수동 확인 | 단일 CLI 도구 | macOS 메뉴 바 모니터 | **UsageDesk** |
| --- | --- | --- | --- | --- |
| **다중 AI 서비스 통합** | 서비스별 탭 개별 이동 | 1개 서비스 중심 | 1~2개 서비스 중심 | **4개 서비스를 한곳에 통합** |
| **작업 중 상시 가시성** | 창 전환 필요 | 터미널 입력 필요 | macOS 전용 | **Windows 상·하단 고정 AppBar / 플로팅 / 트레이** |
| **소모 속도 & 알림** | 현재 비율만 확인 | 수동 출력 | 알림·페이스 일부 지원 | **주간 페이스 그래프(평일 전용 포함) + Windows 임계치·리셋 알림** |
| **런처 & 워크플로우** | 없음 | 없음 | 없음 | **프로그램·스크립트·문서·웹 링크 + 전역 단축키 + 선택적 CPU 표시** |
| **보안 & 문제 진단** | 브라우저 세션 | 로컬 파일 | 키체인 | **로그인 정보 미저장 + 민감정보 자동 마스킹 연결 진단 리포트** |

<table>
  <tr>
    <td width="50%" valign="top">
      <h4>✅ 이런 분께 딱 맞습니다</h4>
      <ul>
        <li>Claude·Codex·Antigravity·Grok 중 <strong>2개 이상을 동시에</strong> 사용하며 리셋 타이밍을 맞춰 작업하는 분</li>
        <li>브라우저를 열지 않고도 <strong>사용량·잔량·추가 사용량 금액·크레딧·소모 페이스</strong>를 즉시 파악하고 싶은 분</li>
        <li>한도 초과 직전에 <strong>Windows 알림</strong>을 받고, 자주 여는 도구·문서도 같은 바에서 실행하려는 분</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h4>➖ 다른 도구가 더 나은 경우</h4>
      <ul>
        <li>macOS 환경의 네이티브 메뉴 바 앱이 필요한 경우 → <em><a href="https://github.com/f-is-h/Usage4Claude">Usage4Claude</a></em></li>
        <li>API 종량제 토큰 과금·팀 청구서 관리가 목적인 경우 → <em>각 서비스 공식 Billing Console</em></li>
        <li>서명된 MSI 기업 배포 패키지나 기업 프록시 관리 UI가 필수인 환경 → <em>현재 개인용 베타 단계</em></li>
      </ul>
    </td>
  </tr>
</table>

| 영역 | 주요 범위 | 상태 |
| --- | --- | --- |
| **멀티 프로바이더 바 & 런처** | Claude · Codex · Antigravity · 다중 모니터 AppBar · 파일/웹 링크 · 전역 단축키 · CPU | ✅ 완료 |
| **탄력성 · 알림 · 페이스 그래프** | 스마트 갱신 · 리셋 검증 · 절전 복귀 · Windows 임계치/리셋 알림 · 평일 전용 페이스 그래프 | ✅ 완료 |
| **사이드바 설정 UI & 연결 진단** | 좌측 네비게이션 + 카드형 라이트/다크 UI · 한/영 전환 · 자동 시작 · 업데이트 확인 · 마스킹 진단 리포트 | ✅ 완료 |

---

## ✨ 주요 기능 쇼케이스

<table>
  <tbody>
    <tr>
      <td width="42%" valign="top">
        <h3>1. 도형·4분할 게이지 · 맞춤 링 색상 · 간결한 캡션</h3>
        <p>한도 종류를 도형으로 즉시 구분합니다: <strong>5h 원형</strong>, <strong>7d 4분할 원형</strong>(<code>+</code> 십자 분할 / <code>×</code> 대각 분할 / 실선 원형 선택 가능), <strong>모델별 사각형</strong>, <strong>추가 사용량</strong>(금액 표시), <strong>Codex 크레딧 육각형</strong>(<code>250</code>, <code>2.5k</code>, <code>∞</code>). 시간 줄은 <code>6d 21hr │ 7d</code>처럼 남은 시간(분자)과 전체 주기(분모)로 간결하게 표시합니다.</p>
        <p><strong>링 아이콘 색상</strong>은 사용량 3단계·서비스별·한도 종류별·단색·<strong>요소별 직접 선택(5h/주간/모델/추가 컬러 피커)</strong> 중 고를 수 있으며, 게이지 중클릭으로 사용량↔잔량을 스프링 애니메이션으로 전환합니다.</p>
      </td>
      <td width="58%" valign="middle">
        <img src="docs/images/toolbar-dark.png" alt="어두운 테마의 UsageDesk 바" />
        <br/><br/>
        <img src="docs/images/toolbar-light.png" alt="밝은 테마의 UsageDesk 바" />
      </td>
    </tr>
    <tr>
      <td width="42%" valign="top">
        <h3>2. 주간 페이스 그래프 · 1클릭 전환</h3>
        <p>상세 창의 <strong>사용량</strong> 탭에서 표준 막대와 <strong>페이스 그래프(시간 경과 대비 소모 속도)</strong>를 1클릭으로 전환합니다. 이상적 페이스 대각선과 충돌 방지 라벨로 현재 소비가 빠른지 여유로운지 바로 판단할 수 있습니다.</p>
        <p>주말을 제외한 <strong>평일 전용(Weekdays-only)</strong> 계산을 지원합니다.</p>
      </td>
      <td width="58%" valign="middle">
        <img src="docs/images/pace-graph.png" alt="사용량 탭 페이스 그래프와 추가 사용량 표시" />
      </td>
    </tr>
    <tr>
      <td width="42%" valign="top">
        <h3>3. 스마트 갱신 · Windows 임계치 알림 · 시간 형식</h3>
        <p><strong>데이터·알림</strong> 탭에서 활성 1분 → 유휴 3/5/10분 <strong>스마트 자동 조절</strong> 또는 고정 주기를 선택합니다. 초기화 예정 시각이 지나면 <code>+1/+10/+30초</code> 정밀 확인이 동작하고, Windows 절전 복귀 시 3초 후 자동 새로고침됩니다.</p>
        <p>5시간(1단)·주간(2단)·추가 사용량(2단) 임계치(<code>50~100%</code>) 및 초기화 완료 Windows 트레이 알림, <code>시스템 / 12h / 24h</code> 시간 형식, 선택적 <strong>Codex 글로벌 리셋 예고(Beta)</strong>를 제공합니다.</p>
      </td>
      <td width="58%" valign="middle">
        <img src="docs/images/data-settings.png" alt="데이터 및 알림 설정 탭" />
      </td>
    </tr>
    <tr>
      <td width="42%" valign="top">
        <h3>4. 사이드바 통합 설정 UI · 다크 모드 · 연결 진단</h3>
        <p><strong>좌측 사이드바 네비게이션 + 카드형 레이아웃</strong>으로 사용량·프로그램·바 표시·데이터·단축키·일반 설정·연결 진단을 한 창에서 관리합니다. 앱 테마는 사이드바에서 바로 바꿀 수 있으며, <strong>Windows 로그인 시 자동 실행</strong>, <strong>GitHub Releases 업데이트 확인</strong>, <strong>기본값 복원</strong>을 지원합니다.</p>
        <p><strong>연결 진단</strong> 탭은 기존 세션을 비파괴적으로 점검하고 토큰·쿠키·Windows 사용자 경로를 자동 마스킹한 영문 Markdown 리포트를 생성합니다.</p>
      </td>
      <td width="58%" valign="middle">
        <img src="docs/images/settings-dark.png" alt="다크 모드 일반 설정 창" />
        <br/><br/>
        <img src="docs/images/diagnostics.png" alt="연결 진단 탭" />
      </td>
    </tr>
  </tbody>
</table>

<details>
<summary><strong>추가 화면 미리보기 열기</strong> — 바 표시 설정 · 넘침 처리(+N) · 파일/웹 링크 등록 · 단축키 · 계정 연결</summary>

<br/>

**바 표시 설정 (세그먼트 탭 · 표시 항목 · 모니터 선택)**
<p><img src="docs/images/display-settings.png" width="840" alt="바 표시 설정 화면" /></p>

<p><img src="docs/images/orbit-settings.png" width="840" alt="서비스 배치표와 펼침 미리보기" /></p>
<p><img src="docs/images/taskbar-settings.png" width="840" alt="트레이 왼쪽 밀착과 여백 설정" /></p>

**좁은 공간의 한 줄 넘침 처리 (`+N` 메뉴)**
<p><img src="docs/images/toolbar-overflow.png" alt="좁은 공간의 넘침 처리" /></p>

**바로가기 · 프로그램, 파일, 폴더, 웹 링크 등록**
<p><img src="docs/images/file-launcher.png" width="840" alt="프로그램 및 파일 실행기" /></p>
<p><img src="docs/images/web-link.png" width="600" alt="웹 링크 등록 창" /></p>

**전역 단축키 설정**
<p><img src="docs/images/hotkey-settings.png" width="840" alt="단축키 설정 화면" /></p>

**Claude · Codex · Antigravity · Grok 연결 대화상자**
<p><img src="docs/images/claude-connect.png" width="620" alt="Claude Code 연결 화면" /></p>
<p><img src="docs/images/codex-connect.png" width="620" alt="Codex CLI 연결 화면" /></p>
<p><img src="docs/images/antigravity-connect.png" width="620" alt="Antigravity 연결 화면" /></p>
<p><img src="docs/images/grok-connect.png" width="620" alt="Grok CLI 연결 화면" /></p>

</details>

---

## 🏗️ 아키텍처 & Powered By

**beta.1**에서는 미니 도킹바·집중 캡슐·트레이와 미리보기가 같은 한도 선택 규칙을 사용합니다. 표시 편집기와 진단 화면은 필요할 때 생성하며, 추적할 프로그램이 없으면 상태 조회 작업을 보내지 않습니다. [검증 기록](docs/verification-beta1.md)에서 측정 조건과 확인 범위를 볼 수 있습니다.

**alpha.5**에서는 사용량 관리에 도메인 주도 설계(DDD)와 헥사고날 구조를 적용했습니다. [UsageService](src/usagedesk/usage_service.py)가 조회 시점과 재시도를 결정하고, 연결을 바꾸기 전 요청의 결과를 걸러낸 뒤 [포트](src/usagedesk/ports.py)를 통해 알림을 전달합니다. [usage_adapters.py](src/usagedesk/usage_adapters.py)에서 실제 서비스와 저장소를 연결합니다. 핵심 규칙은 Qt·Windows·네트워크 없이 테스트할 수 있습니다.

beta.12부터 이전 버전의 로그인 저장 파일을 지웁니다. beta.11 이하에서 올리면 서비스를 다시 연결해야 하며, 그 밖의 설정은 그대로 읽습니다. alpha.5의 [기능별 회귀 검증 기록](docs/verification-alpha5.md)을 확인하세요.

**alpha.4**에서는 주간 한도가 소진됐을 때 5시간 한도에 적용할 규칙을 [quota_rules.py](src/usagedesk/quota_rules.py)로 모았습니다. 이 모듈은 Python 표준 라이브러리만 사용합니다. 제공자가 보낸 원래 값은 보존합니다. 한도를 제공하지 않은 경우에는 미제공으로 표시합니다.

[usage_rows.py](src/usagedesk/usage_rows.py)는 사용량 카드의 Qt 위젯을 관리합니다. 데이터가 그대로면 기존 행을 유지하고 남은 시간과 페이스 그래프의 시각만 갱신합니다. 전체 바와 소형 화면은 같은 입력을 중복 계산하지 않습니다.

여섯 표시 모드를 켠 예시 환경에서 일반 보기의 반복 갱신 중앙값은 3.15ms에서 0.16ms로 줄었습니다. [측정 조건과 검증 범위](docs/verification-alpha4.md)를 확인하세요.

```mermaid
flowchart TB
    UI["Qt views & workers<br/>usage_ui.py · usage_rows.py"]
    APP["UsageService<br/>usage_service.py"]
    DOMAIN["Domain rules<br/>domain.py · quota_rules.py"]
    PORTS["Ports<br/>ports.py"]
    WIRE["Desktop wiring<br/>usage_adapters.py"]
    ADAPTERS["Sessions · notifications · logs<br/>claude_cli.py · codex_cli.py · antigravity.py · grok_cli.py"]
    STORAGE["CredentialVault<br/>credentials.py"]
    STRIP["Taskbar view<br/>taskstrip.py"]
    UI --> SETTINGS["Settings and hotkey changes<br/>application/"]
    SETTINGS --> RULES["Settings · alerts · launcher · versioning<br/>rules/"]
    ADAPTERS --> RULES
    UI --> APP
    UI --> WIRE
    WIRE --> APP
    WIRE --> ADAPTERS
    APP --> DOMAIN
    APP --> PORTS
    ADAPTERS -. implement .-> PORTS
    ADAPTERS --> STORAGE
    STORAGE --> PORTS
    STRIP --> WINDOWS["Windows probe<br/>windows_shell.py"]
    STRIP --> PLAN["Placement rules<br/>taskbar_layout.py"]
```

바·플로팅 버튼·미리보기는 `quota_view.py`에서 한도 선택과 표시 문구를, `quota_paint.py`에서 Qt 그리기를 공유합니다. 테스트에서 모듈 간 상대 임포트의 순환을 검사합니다. 0.2.0-alpha.4 포터블 폴더 실측(인벤토리 생성 전) 71.5 MiB 중 PySide6는 43.6 MiB입니다.

표시 규칙은 `display_options.py`, QSettings 저장은 `display_store.py`, Windows 트레이 감지는 `windows_shell.py`, 배치 계산은 `taskbar_layout.py`에서 담당합니다. 전체 바와 미리보기는 같은 `BarCanvas`로 그립니다.

```text
UsageDesk/
├── src/usagedesk/
│   ├── rules/               # settings, notifications, usage readings, launch targets, SemVer
│   ├── application/         # settings changes, shortcut registration and rollback
│   ├── adapters/            # GitHub, announcements, provider payloads, Windows, diagnostics
│   ├── usage_service.py     # scheduling, retries, sessions and connections
│   ├── ports.py             # provider, vault and notification contracts
│   ├── domain.py            # QuotaLimit, SmartRefreshPolicy, ResetVerificationSchedule, RefreshPolicy, 백오프
│   ├── formatting.py        # 바·상세·페이스·알림 단일 진실 공급원 (색상, 도형 매핑, 카운트다운, 시간 형식, 스프링)
│   ├── notifications.py     # Alert state and notification delivery
│   ├── pace.py              # 주간 경과율·평일 전용(TZ/DST) 수학 + 충돌 방지 라벨 + PaceGraphWidget
│   ├── redactor.py          # 세션 키·쿠키·Bearer·JWT·UUID·Windows 사용자 경로 마스킹
│   ├── applog.py            # 512 KB 상한 2파일 순환 로그, 14일 보관, 반복 축약, 비정상 종료 감지
│   ├── diagnostics.py       # Diagnostics tab and report export
│   ├── preferences.py       # JSON preferences and compatibility imports
│   ├── claude_cli.py / codex_cli.py / antigravity.py / grok_cli.py   # 공식 CLI 조회·응답 정규화
│   ├── cli_link.py / cli_process.py           # CLI 연결 상태 & 자식 프로세스 실행
│   ├── claude_statusline.py # beta.12가 바꾼 Claude Code 상태 줄 복원
│   ├── credentials.py / storage.py            # DPAPI 연결 설정 저장소 & 원자적 설정 저장
│   ├── appbar.py / monitors.py / hotkeys.py / launcher.py / cpu.py  # Windows 데스크톱 통합
│   └── bar.py / ui.py / usage_ui.py / data_settings_ui.py / language_ui.py / welcome_ui.py / appearance.py / shapes.py
├── tests/                   # pytest 자동 테스트 640개 (도메인·탄력성·알림·진단·페이스·UI·다중 모니터·i18n)
├── scripts/                 # test.ps1, build.py, smoke_package.py, package_release.py, render_readme.py
├── licenses/                # Usage4Claude MIT, PySide6 LGPL, 제3자 라이선스 원문
└── .github/workflows/       # Windows CI (버전 일치 검증 · Ruff · pytest)
```

### Powered By — 핵심 기술 역할

| 기술 / 모듈 | UsageDesk에서의 역할 |
| --- | --- |
| **Python 3.13 + `uv`** | `uv.lock` 기반 결정론적 의존성 관리 및 로컬 `.venv` 격리 구성 |
| **PySide6 (Qt 6)** | 커스텀 벡터 게이지(`QPainterPath`), 페이스 그래프, 사이드바 통합 설정 창, 시스템 트레이 |
| **`httpx`** | 업데이트 확인과 선택 기능인 Codex 리셋 예고 조회 |
| **Windows DPAPI & Win32 API (`pywin32`)** | 현재 사용자 범위 연결 설정 암호화, 독립 상·하단 AppBar 도킹, `WM_POWERBROADCAST` 절전 복귀 감지, 전역 단축키, `HKCU\...\Run` 자동 시작 |
| **PyInstaller** | 외부 PATH DLL 오염을 차단한 결정론적 Windows x64 포터블 폴더 번들 생성 |
| **`pytest` + `Ruff` + GitHub Actions** | 640개 자동 테스트, 한/영 UI AST·실행 검사, 버전 일치 검증, 린트 자동화 |

---

## 🔄 갱신 탄력성 · 계정 연결 원리

### 스마트 갱신 · 리셋 검증 · 백오프 흐름

```text
사용량 변화 / 창 열기 / 수동 새로고침 → SmartRefreshPolicy 활성 모드 (1분 간격)
  ├─ 연속 무변화 시 점진 완화: 1분 → 3분 → 5분 → 10분 (고정 주기 모드로 전환 가능)
  ├─ 리셋 예정 시각 도달 시: +1초 → +10초 → +30초 3회 검증 폴링 (reset_at 갱신 즉시 종료)
  ├─ Windows 절전 복귀(WM_POWERBROADCAST): 네트워크 안정화 3초 대기 후 자동 갱신
  └─ 오류 발생 시:
       • 시간 초과·CLI 오류     → 지수 백오프, 수동 갱신은 10초 쿨다운 후 즉시 허용
       • CLI 로그인 필요·CLI 없음 → 자동 갱신 중단 + 연결 진단 버튼 노출
       • Claude가 요금제 사용량을 주지 않음 → 자동 갱신 중단, 다시 연결하면 재개
```

### 서비스별 계정 연결 가이드

> 공식 프로그램이 내주는 값만 읽습니다. 프로그램 버전이나 요금제에 따라 표시 항목이 달라질 수 있습니다.

<details>
<summary><strong>Claude</strong> — 공식 Claude Code 연동</summary>

1. Claude Code에 구독 계정으로 로그인합니다. 터미널용과 Claude 데스크톱 앱에 포함된 것 중 어느 쪽이든 됩니다. 연결 창의 **Claude Code 로그인 열기**로도 로그인할 수 있습니다.
2. **사용량 → Claude → 연결 / 다시 연결**에서 자동으로 찾은 `claude.exe` 또는 `claude.cmd`를 확인하고 **현재 CLI 계정 연결**을 누릅니다.
3. 조회할 때마다 `claude -p /usage`를 잠깐 실행해 구조화된 [`usage_report`](https://code.claude.com/docs/en/agent-sdk/typescript)만 읽습니다. 모델을 호출하지 않으며 대화 기록을 남기지 않습니다.
4. 5시간·7일 한도와 모델별 한도를 표시합니다. API 키로만 쓰는 계정처럼 요금제 한도가 없으면 수치 대신 안내를 표시합니다.

</details>

<details>
<summary><strong>Codex</strong> — 공식 Codex CLI 연동 · Credits</summary>

1. **사용량·계정 → Codex → 연결하기**를 선택합니다. 처음에는 서비스 이름을 눌러도 연결 창이 열립니다. Windows에 등록된 Codex 앱에 포함된 CLI와 일반적인 CLI 설치 위치를 자동으로 확인합니다.
2. **실행 파일을 찾았습니다**가 보이면 **현재 CLI 계정 연결**을 누릅니다. 로그인이 필요하면 **Codex CLI 로그인 열기**에서 ChatGPT 계정으로 로그인한 뒤 연결하세요. 파일을 찾지 못하면 [공식 CLI 설치 안내](https://learn.chatgpt.com/docs/codex/cli)를 확인하고 **다시 찾기**를 누르세요. 직접 선택하려면 **실행 파일 위치 확인 및 변경**에서 CLI용 `codex.exe` 또는 `codex.cmd`를 지정합니다.
3. 조회할 때마다 [app-server](https://learn.chatgpt.com/docs/app-server)를 잠깐 실행해 `account/rateLimits/read` 결과를 읽습니다. CLI의 인증 파일은 읽지 않습니다.
4. *ChatGPT 계정의 Codex 사용 한도*이며 일반 ChatGPT 대화의 메시지 잔량이 아닙니다. 크레딧 잔액이 있으면 육각형 배지로 함께 표시됩니다.
5. **주간 한도 소진 보정**: 계정 전체 주간 한도가 100% 소진되면 5시간 게이지도 구독 잔량 `0%` / `주간 한도 소진`으로 보정하며, 호버 툴팁에 원본 수치를 함께 표시합니다.

</details>

<details>
<summary><strong>Antigravity</strong> — 공식 <code>agy</code> CLI 연동 (공유 모델 그룹 지원)</summary>

1. [공식 설치 안내](https://antigravity.google/docs/getting-started)에 따라 Antigravity CLI(`agy`)를 설치하고 같은 Google 계정으로 로그인합니다(Windows 자동 탐지 경로는 `%USERPROFILE%\.gemini\bin\agy.exe` 또는 `%LOCALAPPDATA%\agy\bin\agy.exe`).
2. `사용량 → Antigravity · Google 계정 → 연결 / 다시 연결`에서 자동 탐지하거나 **agy.exe 선택** 후 **현재 CLI 계정 연결**을 누릅니다.
3. 공식 CLI의 `agy usage --json`에서 반환된 그룹(Gemini 공유 한도, Claude/GPT 공유 한도, 별도 Argon·Neon 등)과 초기화 시각을 표시합니다. 모델 이름만 보고 임의로 한도를 만들어 내지 않습니다.
4. UsageDesk는 Google 로그인 정보·브라우저 쿠키·OAuth 토큰을 읽거나 저장하지 않고 CLI 경로와 연결 여부만 DPAPI로 저장합니다. Antigravity CLI는 EXE 번들에 포함하지 않습니다.

</details>

<details>
<summary><strong>Grok</strong> — 공식 Grok CLI 연동</summary>

1. [Grok CLI](https://github.com/xai-org/grok-build)를 설치하고 로그인합니다(Windows 기본 경로: `%USERPROFILE%\.grok\bin\grok.exe`). 연결 창의 **Grok CLI 로그인 열기**로도 로그인할 수 있습니다.
2. **사용량 → Grok → 연결 / 다시 연결**에서 `grok.exe` 경로를 확인하고 **현재 CLI 계정 연결**을 누릅니다.
3. 조회할 때마다 CLI의 에이전트 모드를 잠깐 실행해 계정 한도를 읽습니다. 이 항목은 xAI 사용 안내서에 없어 CLI 업데이트로 바뀔 수 있습니다.
4. *Grok 제품들이 공유하는 계정 한도*이며 Build 전용 토큰 수가 아닙니다. 월간 한도 요금제는 바의 5h·7d 칸에 나오지 않을 수 있습니다. 사용량 탭의 상세에서 확인하세요.

</details>

**Cursor**는 자동으로 조회하지 않습니다. 사용량 탭의 **Cursor 사용량 열기** 버튼으로 공식 페이지에서 확인하세요.

---

## 🚀 시작하기 · 서비스 매트릭스 · 포터블 빌드

### 1. 실행 및 빌드 방식

| 방식 | 대상 | 명령 / 경로 | 안내 |
| --- | --- | --- | --- |
| **소스 빠른 시작** | Windows 11 x64 + [uv](https://github.com/astral-sh/uv) | `.\setup.ps1` → `.\run.cmd` | `uv.lock` 기준으로 Python 3.13과 의존성을 프로젝트 내부 `.venv`에 격리 설치합니다. |
| **포터블 베타 EXE 빌드** | 로컬 배포 / EXE 실행 | `.\build.ps1` | `dist\0.2.0-beta.22\UsageDesk\`에 포터블 폴더를 생성하고 자동 스모크 테스트까지 검증합니다. **EXE만 옮기지 말고 폴더 전체를 이동**하세요. |
| **릴리스 아카이브 패키징** | 배포 검수 / 무결성 확인 | `python scripts/package_release.py` | EXE ZIP · 대응 소스 ZIP · `SHA256SUMS.txt` 체크섬을 함께 생성합니다. ([DISTRIBUTION.md](DISTRIBUTION.md)) |
| **설치형 EXE 빌드** | Windows x64 · NSIS 3.13 | `python scripts/build_installer.py` | 패키징한 ZIP을 검증하고 사용자별 설치 파일과 SHA-256 파일을 생성합니다. |
| **디버그 UI 시뮬레이터** | 실제 계정 없이 UI/알림/그래프 테스트 | `.\.venv\Scripts\python.exe -m usagedesk.app --debug-ui --window` | 일반 설정 하단에 슬라이더 시뮬레이터가 열려 바·페이스 그래프·배지를 실시간으로 시험할 수 있습니다. |

### 2. 서비스별 지원 기능 매트릭스

| 기능 | Claude | Codex | Antigravity | Grok |
| --- | --- | --- | --- | --- |
| **기본 한도 (5h / 7d / 주간)** | ✅ 5h · 7d · 모델별 | ✅ 5h · 7d | ✅ 공유 그룹별 | ✅ 주간 또는 월간 |
| **크레딧** | — | ✅ 크레딧 잔액(육각형) | — | — |
| **페이스 그래프 & 평일 전용** | ✅ 지원 | ✅ 지원 | ✅ 지원 | ✅ 지원 |
| **Windows 임계치·리셋 알림** | ✅ 지원 | ✅ 지원 | ✅ 지원 | ✅ 지원 |
| **데이터 출처** | Claude Code `/usage` | `codex app-server` | `agy usage --json` | `grok agent` |
| **선택적 로컬 CPU 표시** | ✅ `claude.exe` | ✅ `codex.exe` | — | ✅ `grok.exe` |

### 3. 소스 실행 명령 및 세부 옵션

```powershell
# 1. 최초 환경 구성 및 실행
.\setup.ps1
.\run.cmd

# 2. 상세 창과 함께 시작 / 테스트용 격리 데이터 폴더 사용
.\.venv\Scripts\python.exe -m usagedesk.app --window
.\.venv\Scripts\python.exe -m usagedesk.app --data-dir .dev-data

# 3. 실제 API 호출 없이 UI 시뮬레이터로 미리보기
.\.venv\Scripts\python.exe -m usagedesk.app --data-dir .dev-data --debug-ui --window
```

<details>
<summary><strong>Smart App Control 대응 · 테스트 · README 스크린샷 재생성 안내</strong></summary>

- **Smart App Control이 자동 설치 Python을 차단할 때**: 보안 정책을 끄지 말고 [python.org](https://www.python.org/)의 서명된 공식 Python 3.13을 설치한 뒤 `./setup.ps1 -Python '공식 python.exe 경로'`로 구성하세요. 프로젝트 내 `.python/official-3.13.15/python.exe`가 있으면 우선 사용합니다.
- **전체 테스트 및 린트 실행**:
  ```powershell
  .\scripts\test.ps1
  ```
- **README 스크린샷 재생성 (격리 폴더 + 예시 데이터 전용)**:
  ```powershell
  .\.venv\Scripts\python.exe scripts/render_readme.py --language ko
  .\.venv\Scripts\python.exe scripts/render_readme.py --language en
  ```

</details>

---

## ⌨️ 단축키 · 바 조작 & 로컬 설정

### 바 인터랙션 & 전역 단축키

| 조작 / 단축키 | 동작 |
| --- | --- |
| **게이지 좌클릭** | 상세 창(`사용량` 탭) 열기 및 15초 디바운스 자동 갱신 |
| **게이지 중클릭 (휠 클릭)** | **사용량 ↔ 잔량 1클릭 전환** (감쇠 스프링 애니메이션) |
| **서비스 배지 우클릭** | 해당 서비스만 새로고침 · 사용량/잔량 전환 · 공식 상태 페이지 열기 |
| **바 빈 공간 우클릭 / `⋯` 메뉴** | 모니터로 이동 · 배치 변경 · 통합 설정 · 업데이트 확인 · 종료 |
| **떠 있는 전체 바 어디서든 왼쪽 버튼으로 드래그** | 한도·프로그램·설정 버튼이나 빈 곳에서 끌어도 이동합니다. 드래그 후에는 클릭 동작 없이 위치를 기억합니다. 상단·하단 고정은 유지됩니다. |
| **전역 단축키 (`단축키 설정` 탭)** | 바 표시·숨기기 / 사용량 창 열기 / 프로그램 메뉴 / 사용량 새로고침에 `Ctrl`·`Alt`(+`Shift`) + 키(`F1–F11` 포함) 조합 지정 가능 기본 조합은 순서대로 `Ctrl+Alt+B/U/P/R`입니다. 개별 변경·해제와 추천 조합 복원을 지원합니다. |

<details>
<summary><strong>프로그램 · 파일 · 웹 링크 지원 형식 보기</strong></summary>

- **폴더**는 바로가기에서 추가 → 폴더를 선택하거나 로컬 폴더를 끌어 놓으세요. 실행하면 파일 탐색기로 열립니다.
- **실행 파일**: `.exe`, `.com`, `.cmd`, `.bat`
- **스크립트·도구**: `.py`, `.pyw`, `.ps1`, `.jar`, `.vbs`, `.vbe`, `.js`, `.jse`, `.wsf`, `.wsh`, `.msc`, `.hta`, `.ahk`
- **바로가기·웹 링크**: `.lnk`, `.url`, `.appref-ms`, `https://...` / `http://...` (기본 브라우저로 열기)
- **일반 파일**: HTML, PDF, Office 문서, 텍스트, 이미지, 미디어 등 (`모든 파일`로 확장자 제한 없이 등록 가능)
- 긴 이름은 최대 2줄로 표시하며, 공간이 부족하면 **여백 축소 → 글자 한 단계 축소 → 남는 바 공간 활용 → `+N` 메뉴** 순서로 정리합니다.

</details>

### 로컬 설정 파일 구조 (`%LOCALAPPDATA%\UsageDesk\`)

| 파일 / 폴더 | 역할 |
| --- | --- |
| `secrets/*.dpapi` | 현재 Windows 사용자 범위 DPAPI로 암호화한 연결 여부와 CLI 경로 (`claude`, `codex`, `antigravity`, `grok`) |
| `preferences.json` | 스마트/고정 갱신 주기, 페이스 그래프·평일 전용, 시간 형식, 온보딩·업데이트 확인 상태 |
| `notifications.json` | 임계치 알림 설정 및 주기별 발송 기록 (중복 발송 방지) |
| `display.ini` | 바 테마·크기·화면 모드·배치·모니터 해시·표시 한도·CPU 표시 옵션 |
| `config.json` / `hotkeys.json` / `language.json` | 등록된 프로그램·폴더·웹 링크, 전역 단축키, 앱 언어 및 테마 |
| `logs/current.log`, `logs/previous.log` | 민감정보 자동 마스킹 순환 로그 (총 `512 KB` 하드 상한, 14일 초과 아카이브 자동 정리) |

---

## ✅ 자동 검증 현황 & 🛠️ 핵심 기술 결정

### 정량 검증 결과 (`0.2.0-beta.22` 기준)

| 검증 항목 | 결과 | 검증 범위 |
| --- | --- | --- |
| **`pytest` 단위 · 통합 테스트** | **640 passed (0 failed)** | 스마트 갱신, 백오프, 가짜 Claude·Codex·Grok CLI, 상태 줄 복원, 옛 로그인 삭제, 알림 엔진, 마스킹·로그 순환, 진단 리포트, 페이스 그래프(평일/DST), 링 분할·색상 모드, 다중 모니터, AppBar, 런처, 단축키 |
| **한/영 국제화 AST + 실행 검사** | **PASS (한/영 100% 일치)** | 모든 `tr()` 문자열 리터럴 등록 검증 및 영어 프로세스 실위젯 전수 한글 누수 검사 |
| **Ruff 린트 (`src`, `tests`, `scripts`, `packaging`)** | **0 errors · 0 warnings** | `E4/E7/E9/F/I/UP/B` 규칙 전체 통과 |
| **버전 일치 검사** | **PASS (`0.2.0-beta.22`)** | `pyproject.toml` ↔ `usagedesk.__version__` 일치 자동 검증 (CI 포함) |
| **GUI & 포터블 EXE 스모크 테스트** | **PASS (exit 0)** | `--debug-ui --window --smoke-ms` 및 `build.ps1` → `smoke_package.py` 기동·정상 종료 검증 |
| **GitHub Actions Windows CI** | **구성 완료** | [`.github/workflows/test.yml`](.github/workflows/test.yml) — Push/PR마다 자동 실행 |

### 핵심 기술 결정 & 알려진 범위

- **공식 경로만 사용**: 공식 프로그램이 다른 프로그램에 내주는 값만 읽습니다. 그런 방법을 찾지 못한 서비스는 수치 대신 공식 페이지 링크를 제공합니다.
- **비파괴 진단 설계**: 연결 진단은 평소 조회와 같은 경로를 쓰며 로그인 상태를 바꾸지 않습니다.
- **현재 범위와 한계**:
  - Windows 전용이며 상·하단 고정은 독립 Windows AppBar 방식입니다(탐색기 작업 표시줄 내부 삽입 아님).
  - UNC·네트워크 드라이브·재분석 경로은 지원하지 않습니다.
  - 파일 연결로 열린 앱은 프로세스 추적이나 개별 CPU 측정이 불가해 `CPU —`로 표시될 수 있습니다.
  - 설정 가져오기/내보내기, 기업 프록시 설정 UI, 코드 서명된 설치 프로그램(MSI/NSIS)은 미구현입니다.

---

## ❓ 자주 묻는 질문 (FAQ)

<details>
<summary><strong>Claude·Codex 주간 한도가 소진됐는데 5시간 잔량이 남아 있다고 나오면 어떻게 되나요?</strong></summary>

주간 한도 소진 중에는 5시간 잔량이 남아 있어도 실제로는 사용할 수 없으므로, UsageDesk는 5시간 게이지를 **구독 잔량 0% / 소진 상태 100%**로 자동 보정하고 `주간 한도 소진 │ 5h`를 표시합니다. 호버 툴팁에는 서버 원본 수치와 보정 사유를 함께 보존하며, 주간 한도가 회복되면 원래 표시로 돌아갑니다.

</details>

<details>
<summary><strong>Windows에서 실행할 때 SmartScreen 또는 Smart App Control 경고가 뜨는데 안전한가요?</strong></summary>

유료 코드 서명 인증서가 없는 개인 오픈소스 베타 빌드이므로 Windows가 초기 실행 시 경고를 표시할 수 있습니다. 소스를 직접 감사하거나 `.\build.ps1`로 로컬 빌드해 사용할 수 있으며, Smart App Control이 자동 설치 Python을 차단하면 보안 정책을 끄지 말고 python.org 공식 서명 Python 3.13을 지정해 `./setup.ps1 -Python ...`로 구성하세요.

</details>

<details>
<summary><strong>토큰·쿠키·인증정보가 외부 서버로 전송되거나 진단 로그에 노출되지 않나요?</strong></summary>

UsageDesk는 로그인 토큰이나 쿠키를 읽거나 저장하지 않으며, 개발자 서버나 분석 텔레메트리를 운영하지 않습니다. 공식 CLI가 각 서비스와 통신합니다. 로그와 연결 진단 리포트에는 세션 키·쿠키·Bearer 토큰·JWT·UUID·Windows 사용자 경로를 진입점에서 자동 마스킹하는 `redactor.py`가 상시 적용됩니다.

</details>

<details>
<summary><strong>스마트 갱신(1분 주기) 때문에 429 요청 제한이나 Cloudflare 차단에 걸리지 않나요?</strong></summary>

사용량 변화가 없을 때는 자동으로 `1분 → 3분 → 5분 → 10분`으로 주기를 완화해 불필요한 요청을 줄입니다. 만약 `429`나 Cloudflare HTML 챌린지가 발생하더라도 기존 인증을 폐기하지 않고 서버의 `Retry-After` 헤더와 지수 백오프(최대 30분 + 지터)를 준수해 안전하게 복구합니다.

</details>

<details>
<summary><strong>여러 계정을 전환할 수 있나요?</strong></summary>

beta.12부터는 지원하지 않습니다. 각 공식 프로그램에 현재 로그인된 계정의 수치를 표시합니다. 계정을 바꾸려면 해당 프로그램에서 다시 로그인하세요.

</details>

<details>
<summary><strong>Usage4Claude의 공식 Windows 버전인가요? 무료로 수정·배포할 수 있나요?</strong></summary>

공식 Windows 포트가 아니라 [Usage4Claude](https://github.com/f-is-h/Usage4Claude)(MIT)의 아이디어와 핵심 패턴에서 영감을 받아 Python/Qt로 독립 작성한 프로젝트입니다. UsageDesk 자체 코드는 **MIT License**로 제공되어 저작권 고지만 유지하면 자유롭게 사용·수정·배포할 수 있습니다.

</details>

---

## 🔒 개인정보 · 로컬 저장 및 보안 정책

- **로그인 정보 미저장**: 비밀번호·토큰·쿠키를 읽거나 저장하지 않습니다. 연결 여부와 CLI 경로만 담은 `%LOCALAPPDATA%\UsageDesk\secrets\*.dpapi` 파일은 현재 Windows 사용자 기준 DPAPI로 암호화하고 NTFS ACL로 본인 및 SYSTEM 외 접근을 차단합니다.
- **제로 텔레메트리**: 사용량은 PC의 공식 프로그램에서 읽습니다. 업데이트 확인과 기본 꺼짐인 Codex 리셋 예고만 별도 중계 서버 없이 직접 요청합니다.
- **자동 마스킹 로그**: 로그는 `512 KB` 하드 상한(`current.log` + `previous.log`)과 14일 보관 정책을 따르며, 디버그 실행 시에도 민감정보를 자동 가림 처리합니다.
- **연결 해제의 범위**: 앱 내 연결 해제는 로컬 연결 설정만 지웁니다. Claude Code와 Codex·Antigravity·Grok CLI의 로그인은 유지됩니다.
- **제보 시 주의**: 이슈 제보 시 토큰·콜백 URL·인증 파일·개인 경로가 담긴 화면을 첨부하지 마세요. 상세 보안 정책은 [SECURITY.md](SECURITY.md)를 참고하세요.

---

## 📚 주요 문서 인덱스

| 문서 | 설명 |
| --- | --- |
| [`README.md`](README.md) / [`README.en.md`](README.en.md) | 한국어 · 영문 프로젝트 소개, 기능, 아키텍처, 시작 가이드 |
| [`DISTRIBUTION.md`](DISTRIBUTION.md) | 포터블 베타 배포 구성, 소스 동봉, SHA-256 체크섬 및 라이선스 준수 안내 |
| [`RUNBOOK.md`](RUNBOOK.md) / [`RUNBOOK.en.md`](RUNBOOK.en.md) | 배포 준비, 공개 검수, GitHub Releases 게시 및 롤백 런북 (한/영) |
| [`SECURITY.md`](SECURITY.md) | 자격 증명 취급 범위 및 보안 취약점 제보 절차 |
| [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) | 참고 오픈소스 고정 커밋, 참고 파일 목록, 의존성·로고 라이선스 고지 |
| [`LICENSE`](LICENSE) | UsageDesk MIT 라이선스 전문 |

---

## ⚖️ 라이선스 & 참고 프로젝트

UsageDesk 자체 소스 코드는 [**MIT License**](LICENSE) 하에 배포됩니다.

- ✅ **허용**: 개인·상업적 목적의 자유로운 사용, 복사, 수정, 병합, 게시 및 배포
- 📌 **조건**: 원저작권 고지 및 라이선스 전문([`LICENSE`](LICENSE), [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md), [`licenses/`](licenses)) 유지
- 📦 **참고 프로젝트와 감사**:
  - **[f-is-h/Usage4Claude](https://github.com/f-is-h/Usage4Claude)** — 메뉴 바 모니터 아이디어, Claude·Codex 응답 모델, 스마트 갱신·알림·페이스 그래프·진단·마스킹 로그 아키텍처 참고 (MIT 고지 보존)
  - **[lobehub/lobe-icons](https://github.com/lobehub/lobe-icons)** — Claude·OpenAI·Grok SVG 로고 출처 (MIT 고지 포함)

서비스 이름과 상표의 권리는 각 권리자에게 있으며, 앱 아이콘은 프로젝트 소유자가 제공한 AI 생성 시안을 투명 배경과 다중 해상도 ICO로 정리한 것입니다.
