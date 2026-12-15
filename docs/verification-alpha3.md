# UsageDesk 0.2.0-alpha.3 동작 확인표

설정 화면은 [카드형 작업 표시줄](images/taskbar-settings.png), [서비스 배치](images/orbit-settings.png), [전체 바](images/display-settings.png)에서 확인할 수 있습니다. 예시 데이터로 실제 Qt 위젯을 렌더링했습니다. Windows 테마와 창 높이에 따라 색상과 스크롤 범위가 달라집니다.

| 요구사항 | 확인한 범위 | 근거 |
|---|---|---|
| 작은 창과 배율 | 720×480, 760×600, 1040×880에서 전체 바 항목 보존과 가로 경계를 검사했습니다. 760×600에서 두 작업 표시줄 방식의 네 서비스 영역을 검사하고, 150% 배율로 예시 화면을 확인했습니다. 높이 560 미만에서는 작업 표시줄을 해당 메뉴에서만 미리 봅니다. | test_narrow_preview_wraps_without_changing_live_bar, test_small_taskbar_preview_preserves_all_hit_targets |
| 동시 표시와 복원 | 여섯 모드 동시 활성화·개별 해제·전체 해제, 트레이 접기와 설정 재로드, 기본값 지정 시 다른 화면 유지, 사용 중인 미니 도킹바와 집중 캡슐의 좌표 분리를 확인했습니다. | test_six_modes_independent_and_restore, test_saved_ribbons_have_independent_positions, test_legacy_ribbon_location_migration, test_default_button_keeps_other_modes_and_preview_updates |
| 부채꼴과 밀착 카드 | 중앙에서 위쪽 60도 간격, 상단 반전, 트레이 앞 공간이 부족할 때 원래 아이콘 크기 유지, 마우스 진입과 이탈을 검사했습니다. | test_upper_fan_is_compact_and_flips_at_top, test_strip_hover_and_dismiss |
| 세 대분류와 15개 메뉴 | 각 메뉴를 열어 제목과 선택 상태를 검사했습니다. 메뉴 이동만으로 실제 표시 방식이 바뀌지 않습니다. | tests/test_compact.py의 test_studio_sidebar_all_pages_and_scenarios |
| 검색 · 변경만 보기 | 검색으로 작업 표시줄에 진입하고, 다른 페이지로 이동 후 편집 내용을 확인하고 저장하면 변경 목록이 비워지는지 검사했습니다. | test_search_navigation_and_draft_filter |
| 전체 바 · 미니 · 캡슐 · 트레이 · 플로팅 · 작업 표시줄 | 여섯 표시 방식의 미리보기와 포터블 실행을 검사했습니다. 전체 바는 본체와 같은 그리기 코드를 사용합니다. 미니바는 접기와 복원, 캡슐은 전환과 저장, 트레이는 복구 동작을 검사했습니다. | tests/test_compact.py, scripts/smoke_package.py |
| 플로팅 위치와 방향 | 음수 좌표를 포함한 아홉 위치 × 네 가지 펼침 × 숫자 표시 두 조건에서 겹침과 잘림을 검사했습니다. 저장 모니터가 사라진 경우를 모의했습니다. | test_orbit_placement, test_orbit_hover_zones_and_missing_monitor |
| 중앙과 네 호 | 마우스 위치별 대상, 전체 또는 한 행 표시, 클릭 펼침과 Esc 닫기, 상세 열기를 검사했습니다. 호버 대기 시간은 코드상 처음 350ms, 대상 전환 130ms입니다. | tests/test_compact.py, src/usagedesk/orbit.py |
| 서비스 배치와 독립 실행 | 방향 교환, 펼침 숫자, 호버 끄기, 플로팅과 밀착 모드 동시 실행, 저장 뒤 다시 읽기를 확인했습니다. | test_floating_draft_commit_and_restart_preferences |
| 네 서비스 데이터 | Codex는 한 자리입니다. Gemini는 Antigravity의 Gemini 그룹을, Grok은 Cursor 연결의 주간 한도만 사용합니다. CLI 대체와 한도 합산을 하지 않습니다. 기존 전체 바와 사용량 화면은 원본 연결을 유지합니다. | test_orbit_cursor_only, tests/test_grokbot.py, src/usagedesk/quota_view.py |
| 작업 표시줄 | Windows 기본 버튼 및 별도 밀착 창 전환, 서비스별 툴팁과 클릭 상세, 간격·축소·위로 이동·숨김 계산을 검사했습니다. 밀착은 Windows에서 공간을 예약하지 않습니다. | test_strip_switch_and_popup, test_strip_geometry_and_overflow, test_strip_storage_and_fallback |
| 단축키와 실행기 | 기본 조합·편집·충돌 처리·저장을 검사했습니다. 파일, 링크, 폴더 실행 요청과 형식 저장은 테스트용 실행 대상으로 확인했습니다. | tests/test_hotkeys.py, tests/test_ui.py, tests/test_web_links.py |
| 업데이트 | SemVer 우선순위와 구버전 인식, 로컬 고정 경로 전환, agy 자식 프로세스에만 자동 업데이트 방지 값 true가 지정되는지 검사했습니다. | tests/test_update_checker.py, tests/test_structure.py, tests/test_antigravity.py |

## 실제 환경에서 달라질 수 있는 부분

- 작업 표시줄 미리보기는 Windows DWM 정책과 Explorer 구성에 따라 달라집니다. 설정 내 시뮬레이션은 실제 Windows 화면을 캡처하지 않습니다.
- 자동 숨김과 전체 화면은 계산을 검증했습니다. 사용자 Windows 설정을 바꾸거나 모니터를 물리적으로 분리하지 않았습니다.
- 실제 계정 한도 및 Cursor 인증 상태, 모든 Windows 단축키와의 충돌 여부, 향후 agy 버전의 비공개 환경 변수 동작은 보장하지 않습니다.
- GitHub 업데이트 확인은 릴리스 페이지를 엽니다. 자동 다운로드나 설치 기능은 없습니다. 로컬 빌드 경로 갱신과 별도입니다.
