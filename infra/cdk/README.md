# CDK 雛形 (AWS + Google Document AI Hybrid)

このディレクトリは以下を作成する Python CDK 雛形です。

- API Gateway (HTTP API)
- Lambda `line-ingress` / `line-worker`
- SQS FIFO + DLQ
- DynamoDB 8テーブル（家族氏名辞書・学習ルール・OCR利用制限テーブル含む）
- S3（領収書画像保存）

## 1. 依存インストール
```bash
cd infra/cdk
python -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt
```

## 2. デプロイ前設定
`cdk.json` の `context`（非機密）と、Secrets Manager（機密）で設定します。

- `prefix`
- `region`
- `line_webhook_path`
- `receipt_bucket_name`
- `app_secrets_name`
- `docai_project_id`
- `docai_location`
- `docai_processor_id`
- `line_login_channel_id`（LIFF の明細画面を使う場合。後述）

Secrets Manager のシークレット文字列(JSON)例:
```json
{
  "line_channel_secret": "YOUR_LINE_CHANNEL_SECRET",
  "line_channel_access_token": "YOUR_LINE_CHANNEL_ACCESS_TOKEN",
  "docai_credentials_json": {
    "type": "service_account",
    "project_id": "YOUR_PROJECT_ID"
  }
}
```

シークレット作成/更新例:
```bash
aws secretsmanager create-secret \
  --name linebot/counselingroomy/prod/app-secrets \
  --secret-string file://app-secrets.json

aws secretsmanager put-secret-value \
  --secret-id linebot/counselingroomy/prod/app-secrets \
  --secret-string file://app-secrets.json
```

## 3. DocAI依存Layerの作成
`line-worker` は `google-cloud-documentai` を Lambda Layer から読み込みます。
デプロイ前に1回実行してください。

```powershell
powershell -File infra/cdk/scripts/build_docai_layer.ps1
```

## 4. デプロイ
```bash
cdk bootstrap
cdk deploy
```

デプロイ後、`LineWebhookUrl` の出力を LINE Developers Console の Webhook URL に設定してください。
家族氏名辞書は `FamilyRegistryTableName` 出力の DynamoDB テーブルに保存されます。
訂正学習ルールは `LearningRulesTableName` 出力の DynamoDB テーブルに保存されます。
OCR利用制限カウンタは `OcrUsageGuardTableName` 出力の DynamoDB テーブルに保存されます。
このテーブルは KMS カスタマーマネージドキーで暗号化されます。

このリポジトリでは非機密の実環境値を `cdk.json` に設定済みです。
- `region`: `ap-northeast-1`
- `prefix`: `medstackocr`
- `receipt_bucket_name`: `medstackocr-027496193801-apne1-receipts`
- `app_secrets_name`: `medstackocr/prod/app-secrets`
- `docai_project_id`: `messtackocr`
- `docai_location`: `us`
- `docai_processor_id`: `54aaada2a941413`

## 5. 明細画面（LIFF）用 API

`ledger-api` Lambda が `/api/*` を処理します（同じ HTTP API に同居）。デプロイ後の `LedgerApiBaseUrl` 出力がベース URL です。

| メソッド | パス | 内容 |
| --- | --- | --- |
| GET | `/api/meta` | 年の一覧・医療費の区分・登録済みの家族 |
| GET | `/api/entries?year=YYYY` | 明細一覧と集計 |
| POST | `/api/entries` | 手入力の明細を追加（交通費など） |
| GET / PATCH / DELETE | `/api/entries/{entry_id}` | 明細の取得・修正・削除（OCR 由来なら原本画像も削除） |
| GET | `/api/checks?year=YYYY` | 抜け漏れチェック |

認証は LIFF の ID トークン（`Authorization: Bearer <liff.getIDToken()>`）を LINE の検証 API で確認します。

### LINE Login チャネルの準備
1. LINE Developers Console で、Messaging API チャネルと**同じプロバイダー**に LINE Login チャネルを作成する。
   別のプロバイダーだとユーザー ID が一致せず、LINE で登録した明細が画面に表示されません。
2. チャネル基本設定の「チャネル ID」を `cdk.json` の `line_login_channel_id` に設定する（非機密値）。
3. 未設定のままデプロイすると、API はすべてのリクエストを 401 で拒否します。

## 6. 明細画面（LIFF）の公開

画面（`web/liff/`）は CloudFront から配信し、同じドメインの `/api/*` を明細 API に転送します（CORS 設定は不要）。
LIFF アプリの作成にはエンドポイント URL が必要なため、初回は2回デプロイします。

1. `cdk deploy` を実行し、出力 `LiffEndpointUrl`（`https://xxxx.cloudfront.net/`）を控える。
2. LINE Developers Console の LINE Login チャネルで「LIFF」タブからアプリを追加する。
   - サイズ: `Full`
   - エンドポイント URL: 手順1の `LiffEndpointUrl`
   - Scope: `openid` のみ（`profile` は不要）
   - 友だち追加オプション: `On (Normal)` 推奨（Bot と連携させるため）
3. 発行された LIFF ID を `cdk.json` の `liff_id` に設定し、もう一度 `cdk deploy` する。
   LIFF ID はデプロイ時に `config.json` として画面に配置されます。
4. `https://liff.line.me/<LIFF ID>` をリッチメニューなどに設定すると、LINE から明細画面を開けます。
   `?year=2025` を付けるとその年を開きます（付けない場合、1〜3月は前年、それ以外は今年）。

## 7. 確定申告用の資料とリッチメニュー

- `POST /api/export` で国税庁「医療費集計フォーム」を作り、領収書バケットの `exports/` に一時保存して
  10分有効のダウンロード URL を返します。`exports/` はライフサイクルで1日後に削除されます。
- `liff_id` と `app_secrets_name` が設定されていると、デプロイ時にカスタムリソース（`rich_menu/handler.py`）が
  LINE のリッチメニューを登録し、全利用者の既定メニューにします。
  - チャネルアクセストークンは Lambda が Secrets Manager から読みます（手元には出しません）。
  - このスタックが作ったメニュー（名前が `medstackocr-main` で始まるもの）だけを入れ替え・削除します。
  - API で既定メニューを設定すると、LINE Official Account Manager で設定したメニューより優先されます。
  - メニュー画像を変えるときは `python infra/cdk/rich_menu/make_image.py` で `rich_menu.png` を作り直します
    （ボタンの並びは `handler.py` の `menu_areas` と合わせること）。画像か定義が変わったときだけ登録し直します。

## 8. Node.js 22 サポート終了通知への対応

AWS Lambda の Node.js 22 は **2027年5月30日**にサポート終了となります。
新規作成の停止は7月29日、既存関数の更新停止は8月31日です。
移行先の Node.js 24 のサポート終了予定は2028年4月30日です。
最新の日付は [AWS のランタイム一覧](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html)で確認してください。

このスタックのアプリケーション Lambda は Python 3.12 ですが、CDK は次の Node.js 補助 Lambda も作成します。

- `CustomS3AutoDeleteObjectsCustomResourceProviderHandler...`: LIFF 配信用バケットの削除処理
- `LineRichMenuProviderframeworkonEvent...`: リッチメニュー用カスタムリソースの呼び出し処理

`CustomResourceConfig` でこれらを Node.js 24 に指定しています。対応 API を含む CDK 2.259.0 以降を使用してください。
設定方法は [AWS CDK の CustomResourceConfig](https://docs.aws.amazon.com/cdk/api/v2/docs/aws-cdk-lib.custom_resources-readme.html#setting-lambda-runtimes) を参照してください。
コンソールだけでランタイムを変更すると、次回の CDK デプロイで元に戻ることがあります。CDK の依存と生成コードを更新したうえでデプロイします。

リポジトリのルートから、次の手順で確認します（PowerShell）。
`<profile>` は、このプロジェクトの AWS アカウントに接続するプロファイルに置き換えてください。

```powershell
$AwsProfile = "<profile>"
aws login --profile $AwsProfile --region ap-northeast-1
aws sts get-caller-identity --profile $AwsProfile --region ap-northeast-1

python -m pip install --upgrade -r infra/cdk/requirements.txt
python -m unittest discover -s infra/cdk/tests -v

cd infra/cdk
npx --yes aws-cdk@latest diff MedstackHybridStack --profile $AwsProfile
```

差分で補助 Lambda のランタイムとコードの更新を確認してください。業務 Lambda や Layer などの差分もある場合は、
デプロイする資材（特に上記の DocAI Layer）を準備・確認してから反映します。

```powershell
npx --yes aws-cdk@latest deploy MedstackHybridStack --profile $AwsProfile
```

デプロイ後は、アカウントで有効な全リージョンを調べます。公開済みバージョンも対象に含めます。
次のコマンドは削除・変更を行いません。アクセス拒否などのエラーが出たリージョンは未確認として扱ってください。

```powershell
$RegionOutput = aws ec2 describe-regions --profile $AwsProfile --region ap-northeast-1 --output json
if ($LASTEXITCODE -ne 0) { throw "リージョン一覧の取得に失敗しました" }
$Regions = ($RegionOutput | ConvertFrom-Json).Regions.RegionName
foreach ($AwsRegion in $Regions) {
    Write-Output "Region: $AwsRegion"
    aws lambda list-functions --profile $AwsProfile --region $AwsRegion --function-version ALL --output json --query "Functions[?Runtime=='nodejs22.x'].{Arn:FunctionArn,Version:Version}"
    if ($LASTEXITCODE -ne 0) { throw "Lambda 一覧の取得に失敗しました: $AwsRegion" }
}
```

残った関数は AWS Health の Affected resources と照合します。他のスタックの関数はその管理元で更新してください。
公開済みバージョンは直接変更できないため、新しいバージョンを発行してエイリアス等の参照を切り替えます。
古いバージョンは参照・ロールバック用途を確認してから削除を判断してください。

### 2026年12月2日の本番移行記録

- アカウント `027496193801`、東京リージョンの `MedstackHybridStack` に反映済み（13:24 JST）。
- 変更セット `codex-node24-20261202T042321Z` により、上記2件の `Runtime` のみを `nodejs22.x` から `nodejs24.x` に更新。
  本番テンプレートを基に CloudFormation 経由で更新し、既存のコード・Layer・業務リソースを維持しました。
- スタックは `UPDATE_COMPLETE`、対象2件は `Active` / `Successful`。反映後のテンプレートも予定した差分と一致しました。
- 稼働コードの Create / Update 処理を Node.js 24 で検証済み（外部通信を模擬）。
  AWS 上でも両関数の処理を行わない分岐で起動・応答を確認し、成功しました。
- 有効な全18リージョンを公開済みバージョンも含めて確認し、Node.js 22 の残存は0件でした。
- CDK 2.259.0 で、リッチメニュー有効・無効の両構成のテンプレート検証が成功しました。
