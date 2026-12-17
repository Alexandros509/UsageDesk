[**한국어**](RUNBOOK.md) | [English](RUNBOOK.en.md)

# UsageDesk 배포 런북

Windows x64 포터블 배포를 준비·검증·게시하고 문제가 생겼을 때 복구하는 절차입니다.
명령은 저장소 루트의 PowerShell에서 실행합니다. 이 문서를 추가하거나 Git에 푸시하는 것만으로 Release가 게시되지는 않습니다.

## 1. 배포할 소스 확정

- a34 이후에는 [SemVer 2.0](https://semver.org/lang/ko/)을 적용합니다. 앱·pyproject·ZIP에는 `0.2.0-beta.5`, GitHub 태그에는 `v0.2.0-beta.5`을 씁니다. uv.lock에는 Python 정규형 `0.2.0b5`이 기록됩니다.
- 개발 중에는 `alpha.N`, `beta.N`, `rc.N` 순으로 검증하고 정식판에서 접미사를 제거합니다. 같은 단계에서는 번호를 올립니다. 초기 개발 중 새 기능은 부버전, 호환되는 수정은 수버전을 올립니다. 호환성 변경은 CHANGELOG.md에 기록합니다.
- Windows 11 x64에서 `setup.ps1`로 개발 환경을 준비합니다. 이미 준비했다면 다시 실행할 필요가 없습니다.
- 기능 변경 시 `pyproject.toml`, `uv.lock`, `src/usagedesk/__init__.py`, 두 README의 버전을 맞춥니다. 이미 게시한 버전의 ZIP을 다른 내용으로 교체하지 않습니다.
- 한국어·영어 설명, 예시 화면, 알려진 제한을 최신 동작과 맞춥니다. 화면은 실제 계정 대신 `scripts/render_readme.py --language ko`와 `--language en`으로 생성합니다.
- 의존성을 바꿨다면 `packaging/sources.json`, 런타임 목록과 제3자 고지를 검토합니다. 배포 구성 기준은 [DISTRIBUTION.md](DISTRIBUTION.md)에 있습니다.
- 아래 공개 검수 후 변경을 Conventional Commits 형식으로 커밋·푸시하고, 배포 대상 커밋을 확정합니다.

```powershell
git status --short
git log -1 --oneline
$releaseCommit = git rev-parse HEAD
$releaseVersion = & .\.venv\Scripts\python.exe -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
if ($LASTEXITCODE -ne 0) { throw 'Cannot read release version' }
$releaseDir = Join-Path 'dist' $releaseVersion
```

작업 트리가 깨끗하지 않거나 원격에 대상 커밋이 없으면 다음 단계로 넘어가지 않습니다.

## 2. 공개 파일·개인정보 검수

```powershell
git ls-files
git check-ignore -- language.json hotkeys.json display.ini config.json secrets/claude.dpapi .test-data/example.json
```

- 추적 파일과 커밋 diff에 토큰, 비밀번호, 콜백 URL, 실제 계정 식별자, 개인 경로·이메일, 실제 사용량 화면이 없는지 확인합니다. 위 명령만으로 내용 검수가 끝나는 것은 아닙니다.
- `.gitignore`는 이미 추적 중인 파일을 제거하지 않습니다. 잘못 추적한 파일은 공개 전에 인덱스에서 제외합니다. 이미 노출된 자격 증명은 폐기·재발급하고 [SECURITY.md](SECURITY.md)를 따릅니다.
- `scripts/package_release.py`의 `public_files()`가 소스 ZIP의 허용 목록입니다. 인증 파일, 로컬 설정, 로그, `.test-data`, 실행 중인 사용자 폴더를 추가하지 않습니다.
- `%LOCALAPPDATA%\UsageDesk`와 `%USERPROFILE%\.grok`는 배포 입력이 아닙니다. 개인 설정 백업도 공개 ZIP에 넣지 않습니다.

## 3. 자동 검사와 빌드

```powershell
.\scripts\test.ps1
if (-not $?) { throw 'Tests or lint failed' }
.\build.ps1
if (-not $?) { throw 'Build or packaged smoke test failed' }
git status --short
```

`test.ps1`은 pytest와 Ruff를 실행합니다. `build.ps1`은 의존성 소스 해시·고지를 준비하고, 필요한 Qt 구성으로 EXE를 빌드한 뒤 격리된 설정으로 실행·종료를 검사합니다.
빌드가 추적 파일을 변경했다면 검수·커밋 후 대상 커밋을 다시 확정하고 빌드를 반복합니다. 실패를 무시하고 패키징하지 않습니다.

## 4. EXE 기능 확인

beta.3의 **화면과 실행**에서 전체 바·집중 캡슐·트레이 한 칸·플로팅 버튼·작업 표시줄을 함께 켭니다. 설정 창을 닫은 뒤 플로팅 버튼 위치 유지, 캡슐 단독 접기와 복원, 캡슐 순환·재실행 복원, 팝업 대비·초기화 시간, 작업 표시줄 서비스별 아이콘·상세 창·최소화·모드 전환 시 정리를 확인합니다. 이중 링은 안쪽 5h·바깥 주간이며 같은 계정/공유 그룹만 묶어야 합니다. 미제공 기간을 0%로 만들거나 독립 그룹을 합산하면 안 됩니다. `scripts/render_compact.py --output <전용 결과 폴더>`는 실제 계정 대신 가상 한도로 Qt 화면을 렌더링합니다. 자동 테스트의 offscreen 창 검사는 실제 Explorer 버튼 배치 검증과 구별합니다.

AI 서비스 이름 표시를 켰다 끄며 폭이 줄고 다시 복원되는지 확인합니다. 이름을 숨겨도 아이콘·호버·접근성 이름·게이지가 유지되어야 하며, CPU 사용 시 아이콘 아래 숫자가 겹치지 않아야 합니다. 작게/기본/크게, 재실행·트레이 복원, 프로그램 이름 유지를 확인합니다. 직접 선택에서 Grok 한도를 모두 해제하고 전체 숨김을 켜면 Grok의 이름·아이콘·CPU가 모두 사라지되 별도 선택한 Grok Bot은 유지되어야 합니다. Antigravity도 이름 표시 설정과 관계없이 시간 줄에는 모델명 없이 5h·7d만 표시해야 합니다. 각 모델 그룹은 게이지 호버와 상세 화면에서 구분되는지 확인합니다.

Antigravity는 공식 `agy -p /usage --output-format json`의 그룹/버킷을 사용합니다. Gemini·Argon·Neon·Claude/GPT 그룹, 공유 버킷 중복 제거, 누락값 `—`, 같은 그룹의 주간 소진, 다른 서비스·그룹과의 분리, 연결 복원·해제, CLI 누락·비정상 출력·출력 크기 제한·시간 초과·취소를 확인합니다. 로그인 UI는 사용자에게 맡기며, 실계정 조회 성공을 가짜 CLI 테스트로 대체해 보고하지 않습니다. CLI는 별도 설치하며 토큰을 배포하거나 Google 내부 API를 직접 호출하지 않습니다.

Grok Bot 추가 시 로컬 Cursor/수동 웹 세션 연결, 암호화 저장·재실행 복원·연결 해제를 확인합니다. 연결 전에는 바 공간을 차지하지 않아야 합니다. 38% 사용/62% 잔량, 초기화·호버·숨김, 4개 서비스의 좁은 화면 넘침, 401 후 조회 중단과 429 대기 준수를 가짜 인증으로 검증합니다. 실제 계정 수치와 대조하기 전에는 실계정 연동 검증 완료로 보고하지 않습니다.

실제 사용자 설정을 건드리지 않는 고유한 시험 폴더를 사용합니다.

```powershell
$smokeData = Join-Path (Get-Location) ('.test-data\release-' + [guid]::NewGuid().ToString('N'))
$releaseExe = Join-Path $releaseDir 'UsageDesk\UsageDesk.exe'
& $releaseExe --data-dir $smokeData --window
```

- 톱니바퀴와 `⋯ → 설정`이 같은 관리 창을 여는지 확인합니다.
- 한국어/English 변경 후 재시작, 창 테마 밝게/어둡게 전환, 메뉴·드롭다운 가독성을 확인합니다.
- 바 길이를 왕복 변경하고, 상단·하단·떠 있는 배치가 트레이 전환 및 재실행 후 유지되는지 확인합니다.
- 바 우클릭/`⋯ → 모니터로 이동`으로 상·하단 고정을 유지하며 모니터를 왕복합니다. 이전 화면의 작업 영역이 복구되고 새 화면에서 바와 최대화 창이 겹치지 않아야 합니다. 100%/150% 등 배율이 다른 화면도 포함합니다.
- 표시 모니터의 마지막 사용/항상 주 모니터/지정 모니터 설정, 재실행·트레이 복원, 주 모니터 변경을 확인합니다. 모니터 분리 시 주 화면으로 이동하고, 재연결 시 복귀 옵션을 켜면 원래 화면으로, 끄면 주 화면에 남아야 합니다. 실제 모니터 전원·케이블 조작은 사용자 작업을 방해하지 않는 시간에 별도로 검증합니다.
- 한도 선택·서비스 전체 숨김, 사용량/잔량, 초기화 시간과 호버, 긴 프로그램 이름과 `+N` 메뉴를 확인합니다.
- 시험용 파일을 등록해 실행하고 단축키 지정·충돌·해제를 확인합니다. 개인정보가 있는 파일로 테스트하지 않습니다.
- 추가·수정 창의 종류를 파일/웹 링크로 전환하고 입력 보존·저장을 확인합니다. 로컬 시험 URL이 바·트레이에서 기본 브라우저로 열리는지, 링크에는 작업 폴더·콘솔 설정이 표시되지 않는지 확인합니다. 링크를 등록한 설정은 0.1.0a20 이상으로 엽니다.
- 실제 계정 확인이 필요하면 별도로 승인한 계정으로 진행합니다. 값 누락이 사용량 0%로 바뀌지 않는지, 이전 데이터 안내·정상 응답 후 복구가 동작하는지 확인합니다. 시험 인증정보는 배포물에 넣지 않습니다.
- Grok은 가짜 토큰으로 만료 전 갱신·401 재시도·동시 잠금·갱신 토큰 폐기·통신 오류·저장 실패·연결 해제를 검증합니다. CLI 재로그인 후 자동 복구와 연결 해제 계정의 조회 중단도 확인합니다.
- Grok 응답에 사용률 없이 기간만 있을 때 `—`·초기화 시각과 인증 연결 상태를 확인합니다. 이전 수치 보존은 같은 기간에만 적용하고, 저장 버튼의 밝은/어두운 테마 대비도 확인합니다.
- `⋯ → 종료`로 완전히 종료한 뒤 재실행과 중복 실행 전달을 확인합니다. 창의 X는 완전 종료가 아닙니다.

## 5. 대응 소스와 체크섬 생성

```powershell
& .\.venv\Scripts\python.exe scripts/package_release.py
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed' }
& .\scripts\test_updater.ps1
& .\scripts\sign_update.ps1
Get-Content (Join-Path $releaseDir 'SHA256SUMS.txt')
Get-FileHash -Algorithm SHA256 -LiteralPath `
  (Join-Path $releaseDir "UsageDesk-$releaseVersion-windows-x64.zip"), `
  (Join-Path $releaseDir "UsageDesk-$releaseVersion-sources.zip")
```

출력 해시를 `SHA256SUMS.txt`와 비교하고 두 ZIP을 별도 폴더에 풀어 확인합니다.

- EXE ZIP: 실행 파일, `_internal`, `licenses`, 배포 고지와 `BUNDLE-INVENTORY.json`을 포함해야 합니다.
- 소스 ZIP: 같은 버전의 앱 소스·빌드 스크립트·양언어 문서와 `third-party-sources`의 대응 의존성 소스를 포함해야 합니다.
- 추출한 EXE를 깨끗한 시험 설정으로 실행합니다. ZIP 검사 실패, 누락된 고지·소스, 개인정보 포함이 있으면 게시를 중단합니다.

## 6. GitHub Release 초안과 게시

아래 명령은 **초안만 생성**합니다. 기존 태그/Release가 있으면 먼저 상태를 확인하고 덮어쓰지 않습니다.

```powershell
gh auth status
if ($LASTEXITCODE -ne 0) { throw 'GitHub authentication required' }
gh release create "v$releaseVersion" `
  (Join-Path $releaseDir "UsageDesk-$releaseVersion-windows-x64.zip") `
  (Join-Path $releaseDir "UsageDesk-$releaseVersion-sources.zip") `
  (Join-Path $releaseDir 'update.json') `
  (Join-Path $releaseDir 'update.json.sig') `
  (Join-Path $releaseDir 'SHA256SUMS.txt') `
  --repo Alexandros509/UsageDesk --target $releaseCommit `
  --title "UsageDesk $releaseVersion" --draft --prerelease `
  --notes 'Draft: add reviewed Korean and English release notes before publishing.'
if ($LASTEXITCODE -ne 0) { throw 'Release draft creation failed' }
```

초안에서 변경 사항·설치/업데이트 방법·알려진 제한을 한국어와 영어로 작성합니다.
대상 커밋, 버전, 첨부 파일 5개, 해시, 고지와 대응 소스를 재확인합니다.
서명하지 않은 베타 배포라는 점을 명시하고, 검토가 끝난 뒤 GitHub에서 명시적으로 게시합니다.
문서 푸시와 Release 게시를 별개 작업으로 취급합니다.

## 7. 설치 교체와 롤백

1. `⋯ → 종료`로 앱을 종료합니다. 실행 파일이 잠겨 있으면 교체를 중단합니다.
2. 기존 실행 폴더를 날짜·버전이 표시된 별도 폴더로 백업합니다. 이동·삭제 전 절대 경로가 의도한 설치 위치 안에 있는지 확인합니다.
3. 새 ZIP의 **전체 UsageDesk 폴더**를 설치합니다. EXE만 교체하거나 서로 다른 버전의 `_internal`을 섞지 않습니다.
4. `%LOCALAPPDATA%\UsageDesk`와 Grok CLI 인증 폴더는 유지합니다. 언어·배치·단축키·연결 상태를 확인합니다.
5. 문제가 생기면 새 앱을 종료하고 백업한 이전 실행 폴더로 복구합니다. 구버전이 새로운 설정 형식을 지원하지 않으면 개인 설정을 지우지 말고 격리된 `--data-dir`로 확인합니다.
   0.1.0a24의 모니터 선택 필드는 기존 표시 설정에 추가됩니다. 구버전은 이 필드를 사용하지 않으며, 필요하면 신버전에서 **항상 주 모니터**로 바꾼 뒤 롤백합니다. 인증·프로그램·단축키 저장 형식은 변경하지 않습니다.
   0.1.0a30의 표시 방식·마지막 표시 방식·집중 서비스 필드도 추가 설정입니다. 문제 발생 시 **기존 전체 바**로 바꾸거나 트레이에서 바를 복원합니다. 구버전으로 되돌리기 전 기존 전체 바로 전환하면 기존 배치를 그대로 사용할 수 있습니다. 인증 데이터 마이그레이션과 되돌릴 수 없는 변경은 없습니다.
6. 배포 버전·커밋·검증 결과·해시·알려진 문제를 Release 기록에 남깁니다. 인증정보나 개인 경로는 기록하지 않습니다.


## 앱 업데이트 서명

Windows .NET Framework 4.8 C# 컴파일러로 빌드합니다. 패키징 후 배포 계정의 내보내기 불가 CNG 키 `UsageDesk.Release.P256.v1`으로 최종 ZIP 정보를 서명합니다. 두 ZIP과 체크섬에 update.json과 update.json.sig를 추가해 게시합니다. 같은 버전에 다른 파일을 다시 서명하지 마세요. 통합 시험에는 임시 키를 사용합니다. 서명키를 잃으면 새 공개키가 들어 있는 버전을 수동으로 설치해야 하므로 PC 교체 전 기존 키로 키 전환 버전을 배포합니다. Authenticode와는 별개입니다.
