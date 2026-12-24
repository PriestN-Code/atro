# 貢獻者授權協議（CLA）／Contributor License Agreement

> **目前未啟用（2026-12-09）。** 公開初期不收程式碼 PR，只收問題回報、翻譯與外掛（見 `CONTRIBUTING.md`），所以現在沒有人需要簽。將來要收程式碼時，會先修訂這份並公告後才啟用。
> **NOT IN EFFECT.** Code pull requests are not accepted for now; nobody needs to sign this. It will be revised and announced before it is used.

## 為什麼要簽？／Why

Atro 的介面與外掛系統以 GPLv3 公開，並附 GPLv3 第 7 條附加許可，讓介面能和獨立的 `atro-alg` 一起散布（見 `LICENSING.md` 第 3 節）。這段附加許可只有著作權人能給；`plugin_sdk` 是 MIT。沒有 CLA，社群送來的修改著作權留在貢獻者手上，維護者（神父（PriestN），下稱「維護者」）就不能讓它也適用那段附加許可。

The UI and plugin system are published under GPLv3 with an additional permission under section 7 that lets the UI be distributed together with the separate `atro-alg` program (see `LICENSING.md` section 3). Only copyright holders can grant that permission. Without a CLA, a contributed change stays solely under the contributor's copyright and could not be covered by it.

## 誰要簽？／Who must sign

- **要簽**：對公開倉庫送 PR 的人——`desktop/`、`plugin_sdk/`、官方內建外掛（`desktop/plugins/`）、文件、翻譯。
- **不用簽**：在自己電腦上做（或叫 AI 做）的外掛、分享給朋友的外掛。著作權歸作者，授權由作者在 `plugin.json` 的 `license` 自己選。
- You must sign to submit a pull request to the public repository. You do not need to sign to write plugins for your own use or to share plugin files directly; you keep the copyright and choose the license in `plugin.json`.

## 協議內容（授權型，參考 Apache ICLA）／Terms (license-type, modelled on Apache ICLA)

1. **定義**　「貢獻」＝你有意提交給維護者、納入本專案的任何程式碼、文件或其他作品（含修改）。
2. **著作權授權**　你**保留**貢獻的著作權，並授予維護者與本專案的接收者一項永久、全球、非專屬、免權利金、不可撤銷的著作權授權：重製、改作、公開展示、公開演出、再授權及散布你的貢獻與其衍生作品，**包含以閉源（非 GPL）條款散布**。
3. **專利授權**　你授予一項永久、全球、非專屬、免權利金、不可撤銷的專利授權（僅限你擁有、且單獨或與本專案合併時必然被你的貢獻侵害的專利權利），用於製造、使用、販售、進口及以其他方式移轉貢獻。若你對任何人提起專利訴訟，主張本專案或某貢獻侵害專利，則依本條授予該人的專利授權於起訴當日終止。
4. **聲明與保證**　你聲明：(a) 你有權作出這份授權（若貢獻屬於雇主，雇主已同意或放棄權利——公司請改簽公司版 CCLA）；(b) 貢獻是你的原創，或你已清楚標明第三方來源與授權；(c) 貢獻不含你不得揭露的機密。
5. **不保證**　除上述聲明外，貢獻依「現狀」提供，不附任何明示或默示保證。
6. **不收費、不保證採用**　維護者沒有義務採用任何貢獻。
7. **署名**　維護者會在貢獻者名單中保留你的姓名（你可要求不列名）。
8. **你保留的權利**　你仍可把自己的貢獻用在其他地方、以任何授權條款散布。
9. **不涵蓋保密模組**　本專案的閉源模組（切機位、剪點、亮點評分、排片節奏、自動混音等）不接受外部貢獻；`core/` 內任何屬於這些模組的檔案不在本 CLA 的徵求範圍。

## 怎麼簽？／How

- PR 第一次送出時，CLA 機器人（例如 CLA Assistant）會留言請你簽；簽過一次就記住。
- 公司貢獻者另簽公司版（參考 Apache CCLA）。
- 簽署＝在 PR 留言回覆：`I have read the CLA Document and I hereby sign the CLA`，或依機器人指示。

## 待律師確認

- 授權型 vs 轉讓型（目前建議授權型：貢獻者保留著作權，社群接受度較高）。
- 外掛透過「指令＋JSON」、在另一個行程執行，是否算分開的程式（L0 的 `panel.json` 只是資料檔，問題較小；第二期的 L2 著色器會被 App 載入，風險較高）。
- 台灣法律下的準據法、管轄與個資（姓名、Email）處理條款。
