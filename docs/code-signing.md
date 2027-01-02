# 코드 서명 (Azure Artifact Signing)

`jaix.exe`·`jaixw.exe`·`jaix-setup.exe` 에 기관 이름으로 서명하는 단계가 `.github/workflows/jaix-setup.yml` 에 들어 있다. **지금은 꺼져 있다.** 기관 심사가 끝나고 아래 준비를 마친 뒤 저장소 변수 `JAIX_SIGN` 을 `on` 으로 바꾸면 다음 묶음 태그부터 서명한다.

## 켜기 전 준비
1. Azure 포털의 서명 계정에서 기관 심사(Identity validation)가 **Completed** 인지 본다.
2. 같은 계정의 **Certificate profiles** 에서 **Public Trust** 프로필을 만든다.
3. Microsoft Entra 에 앱을 등록하고 **Federated credential** 을 넣는다. 비밀(client secret)은 만들지 않는다.
   - 시나리오: GitHub Actions · 저장소 `jeju-inst/jaix-kit` · Entity type **Environment** · 이름 `release-signing`
4. 그 앱에 서명 계정의 **Artifact Signing Certificate Profile Signer** 역할을 준다.
5. GitHub 저장소 Settings → Environments 에 `release-signing` 을 만들고, Deployment branches and tags 를 태그 `v*` 만 허용으로 둔다.
6. 저장소 변수(Settings → Secrets and variables → Actions → **Variables**)를 넣는다. 모두 식별자이고 비밀번호가 아니다.

| 변수 | 값 |
|---|---|
| `AZURE_CLIENT_ID` · `AZURE_TENANT_ID` · `AZURE_SUBSCRIPTION_ID` | 3의 앱, 테넌트, 구독 ID |
| `SIGNING_ENDPOINT` | 서명 계정 지역의 주소. Korea Central 은 `https://krc.codesigning.azure.net` |
| `SIGNING_ACCOUNT` · `SIGNING_PROFILE` | 서명 계정 이름, 2의 프로필 이름 |
| `SIGNING_SUBJECT` | 인증서의 게시자 이름(CN) 그대로. 다르면 빌드가 멈춘다 |
| `JAIX_SIGN` | `on` 이면 켜짐. 없거나 다른 값이면 꺼짐. **마지막에 넣는다** |

## 동작
- **묶음 태그 빌드에서만** 서명한다. PR·수동 브랜치 빌드는 서명하지 않는다.
- 실행파일 서명 → 설치본 만들기 → 설치본 서명 → 검사(상태·게시자·타임스탬프) → Azure 로그아웃 순서다.
- 켠 상태에서 서명이 실패하면 그 판의 릴리스도 실패한다. 급하면 `JAIX_SIGN` 을 `off` 로 바꾸고 다시 돌린다.

## 아직 하지 않는 것
- 제거기(`unins000.exe`)와 `_internal` 안의 라이브러리는 서명하지 않는다. 스마트 앱 컨트롤이 켜진 PC 에서 이것만으로 통과하는지는 켠 뒤 실기로 확인한다.
- 서명해도 SmartScreen 경고가 바로 없어진다는 보장은 없다. 설치 안내 문구(README, `docs/install-guide.md`)는 서명된 판을 실제로 확인한 뒤 고친다.
