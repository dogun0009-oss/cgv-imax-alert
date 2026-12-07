# 용아맥 '듄: 파트 3' 예매 오픈 텔레그램 알리미

CGV 용산아이파크몰 IMAX관에 **듄: 파트 3**의 새 날짜나 새 회차가 열리면 텔레그램으로 알려 줍니다.
GitHub Actions에서 5분마다 돌기 때문에 PC를 켜 둘 필요가 없습니다.

- '듄: 파트 2 특별판' 재상영이나 4DX·SCREENX 회차는 알리지 않습니다.
- 처음 실행하면 "감시를 시작했어요" 메시지와 함께 지금 열려 있는 날짜 범위를 보내 줍니다. (텔레그램 연결 테스트 겸용)
- 그 뒤로는 **새로 열린 것만** 알려 줍니다. 이미 알린 회차는 `state.json`에 기록됩니다.

## 설정 (5분)

1. GitHub에서 새 저장소를 만듭니다. **Public**을 권장합니다.
   (5분마다 실행하면 한 달에 약 8,000분이 필요한데, Private 저장소는 무료 한도가 월 2,000분입니다.
   토큰은 아래처럼 Secrets에 넣으므로 Public이어도 노출되지 않습니다.)
2. 이 폴더의 파일을 모두 올립니다. `.github/workflows/cgv-imax-alert.yml` 경로가 그대로 유지돼야 합니다.
3. 저장소 **Settings → Secrets and variables → Actions → New repository secret**에서 두 개를 추가합니다.
   - `TELEGRAM_BOT_TOKEN`: 봇 토큰 (예: `123456:ABC-...`)
   - `TELEGRAM_CHAT_ID`: chat ID (예: `987654321`)
4. **Settings → Actions → General → Workflow permissions**에서 *Read and write permissions*를 선택하고 저장합니다.
5. **Actions** 탭 → *CGV IMAX 예매 오픈 알림* → **Run workflow**로 한 번 수동 실행합니다.
   텔레그램에 "🎬 감시를 시작했어요" 메시지가 오면 완료입니다.

> 봇에게 먼저 아무 메시지나 한 번 보내 둬야 봇이 나에게 메시지를 보낼 수 있습니다.

## 알림 예시

```
🚨 용아맥 '듄: 파트 3' 새 날짜 예매 오픈!
• 12/18(금): 07:45 잔여 624, 11:30 잔여 600

➕ 기존 날짜에 회차 추가
• 12/17(목): 22:30 잔여 100

예매: https://cgv.co.kr/cnm/movieBook/cinema
```

## 바꾸고 싶을 때

워크플로 파일의 `env` 값만 바꾸면 됩니다.

| 값 | 의미 | 예 |
| --- | --- | --- |
| `SITE_NO` | 극장 코드 | `0013` 용산아이파크몰 |
| `MOVIE_KEYWORD` | 영화명 (공백·기호 무시, 부분 일치) | `듄: 파트 3` |
| `SCREEN_KEYWORD` | 상영관명 (부분 일치) | `IMAX`, `4DX`, `SCREENX` |

감시를 끝내려면 Actions 탭에서 워크플로를 **Disable**하세요.

## 알아 둘 점

- **GitHub 예약 실행은 정확하지 않습니다.** 5분으로 설정해도 붐비는 시간에는 10~20분 이상 밀리기도 합니다.
  오픈 직후 몇 분 안에 매진되는 회차라면 이 알림만으로는 늦을 수 있습니다.
- CGV 사이트의 **비공식 내부 API**를 씁니다. CGV가 사이트를 바꾸면 동작이 멈출 수 있습니다.

## 접속이 막힐 때

CGV는 Cloudflare로 봇 접속을 막고 있어서, GitHub 서버 IP에서 접속하면 403으로 거절당하는 경우가 있습니다.
이 스크립트는 Chrome 흉내(`curl_cffi`)로 최대한 피하지만, 3번 연속 막히면 텔레그램으로 "⚠️ CGV가 접속을 막고 있어요" 메시지를 보냅니다.

그 메시지를 받았다면 **집 PC나 맥에서 직접 돌리는 방법**이 가장 확실합니다. 가정용 인터넷은 거의 막히지 않습니다.

```bash
pip install curl_cffi
export TELEGRAM_BOT_TOKEN="봇토큰"
export TELEGRAM_CHAT_ID="chatID"
# 5분마다 실행
while true; do python cgv_imax_alert.py; sleep 300; done
```

Windows라면 PowerShell에서:

```powershell
pip install curl_cffi
$env:TELEGRAM_BOT_TOKEN="봇토큰"; $env:TELEGRAM_CHAT_ID="chatID"
while ($true) { python cgv_imax_alert.py; Start-Sleep 300 }
```

맥은 잠자기 상태가 되면 멈추므로 `caffeinate -s` 를 앞에 붙여 실행하세요.
