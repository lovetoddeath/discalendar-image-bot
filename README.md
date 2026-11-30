# DisCalendar 月間画像Bot

日本時間の今月・来月をPNGにし、「餃子」サーバーの指定チャンネルに1件の投稿として載せます。初回と、前回から表示内容が変わったときに、今月・来月の2枚をまとめて新しく投稿します。過去の投稿は履歴に残ります。月が変わると対象の2か月が切り替わります。複数日予定は週・月の境界で帯を分け、終日の終了日（iCalの排他的な終了日）は含めません。

## 1. Discordで投稿先を決める

Discordの「ユーザー設定 → 詳細設定 → 開発者モード」をオンにし、投稿先のテキストチャンネルを右クリックして「チャンネルIDをコピー」を選びます。そのチャンネルでBotに「チャンネルを見る」「メッセージを送信」「ファイルを添付」「メッセージ履歴を読む」が必要です。画像には予定名と時間が表示されるので、閲覧を許可したいメンバーだけが見られるチャンネルを選んでください。

## 2. Windowsで色と画像を確認する

ZIPを展開し、`calendar_bot.py` があるフォルダーでPowerShellを開きます。Python 3.12をインストールし、次を実行します（`python` が使えない場合はインストール後にPowerShellを開き直してください）。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe calendar_bot.py --demo
```

次の入力欄は文字が隠れます。手元のフィードURLを貼ってEnterを押します。コマンドには秘密そのものを書かず、チャットにも貼らないでください。

```powershell
$env:ICAL_FEED_URL = [System.Net.NetworkCredential]::new('', (Read-Host 'iCal URL' -AsSecureString)).Password
.\.venv\Scripts\python.exe calendar_bot.py --inspect-colors
.\.venv\Scripts\python.exe calendar_bot.py --preview
```

`--inspect-colors` は対応する色項目の名前と件数だけを出します。予定ごとに有効な色があればそれを使用し、なければフィード全体の色、どちらもなければ予定名から決めた色を使います。DisCalendarの公開資料はiCal購読を説明していますが、予定ごとの色の書き出しは明記していません。[DisCalendar公式更新履歴](https://discalendar.app/changelog) · [iCalendarのCOLOR仕様](https://www.rfc-editor.org/rfc/rfc7986#section-5.9)

`preview` フォルダーに今月・来月の画像が生成されます。実際の予定が入った画像や生のICSはGitHubにアップロードしないでください。

## 3. Discordに投稿する

同じPowerShellでBotトークンを非表示の入力欄に、チャンネルIDを通常の入力欄に入力します。

```powershell
$env:DISCORD_BOT_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Bot token' -AsSecureString)).Password
$env:DISCORD_CHANNEL_ID = Read-Host 'Discord channel ID'
.\.venv\Scripts\python.exe calendar_bot.py --once
```

Discordに2枚出たら、同じコマンドを再度実行して「変更なし」と表示されることを確認できます。次に予定を追加・変更・削除して実行すると、新しい投稿が作られます。

```powershell
.\.venv\Scripts\python.exe calendar_bot.py --watch
```

`--watch` は直ちに確認を始め、その後は5分ごとにフィードを確認します。Ctrl+Cで停止します。Windowsがスリープ・終了すれば止まります。環境変数はこのPowerShellと子プロセスにだけ渡り、ウィンドウを閉じると消えます。`.env.example` は環境変数名の一覧です。プログラムは `.env` を自動読込しません。

## PCを消しても動かす

### GitHub Actions（公開リポジトリ）

同梱の `.github/workflows/calendar.yml` を使用できます。ZIPの中のファイルをリポジトリのルートに置き、`.github` フォルダーも含めます。リポジトリの「Settings → Secrets and variables → Actions → Secrets → New repository secret」に次を1件ずつ登録します。

| 名前 | 値 |
| --- | --- |
| `ICAL_FEED_URL` | 手元のDisCalendarのフィードURL |
| `DISCORD_BOT_TOKEN` | 手元のBotトークン |
| `DISCORD_CHANNEL_ID` | 投稿先チャンネルID |

「Actions → DisCalendar image → Run workflow」で手動実行できます。`inspect_colors` をオンにすると色の集計だけを実行します。通常実行で初回投稿を確認したら、同じ設定画面の「Variables」で `CALENDAR_SCHEDULE` を `enabled` にすると、毎時02分から5分刻みの確認が有効になります。旧版の `DISCORD_MESSAGE_ID` は設定から削除できます。ローカルの `--watch` とGitHubの定期実行は片方だけを使います。

標準ランナーは公開リポジトリで無料です。実行が遅延・省略されることがあり、リポジトリに60日間活動がないと定期実行は無効になります。非公開リポジトリのGitHub Freeは月12米ドル相当の枠です。この構成の標準Linuxランナーでは、30日連続で5分ごとに実行すると最低8,640分相当で、無料枠を超えます。[GitHub公式課金資料](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [定期実行の制約](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) · [分単位の切り上げ](https://docs.github.com/en/actions/how-tos/monitor-workflows/view-job-execution-time)

### Oracle Cloud Always Free（Linuxの仮想マシン）

無料対象VMが確保できれば、PCを切っても `--watch` を常駐できます。対象リソースには地域や在庫の制約があり、低負荷のVMは回収される場合があります。Ubuntuでは `fonts-noto-cjk` とPython 3.12、仮想環境、`requirements.txt` が必要です。継続運用時は `systemd` のサービスで `--watch` を起動し、`EnvironmentFile` に3つの必須環境変数を設定します。そのファイルに対するアクセスはサービス管理者に限定します。[Oracle公式の無料枠・回収条件](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

## エラー時

- **フィード取得エラー**。URLの入力、DisCalendarでフィードが有効かを確認します。フィードの取得や読み込みに失敗した回ではDiscordを更新しません。
- **Discord HTTP 401**。Botトークンを確認します。
- **Discord HTTP 403**。投稿先のチャンネル権限を確認します。

