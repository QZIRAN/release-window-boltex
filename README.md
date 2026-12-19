# Release Window

Release Window helps Node.js maintainers decide when to move a runtime and what to verify before cutover. It runs as a declarative live Boltex dashboard. The only app file is [release-window.yaml](apps/release-window/utilities/release-window.yaml). The test tools stay outside the app.

## Try the workflow

Use Boltex 0.1.186 or newer. Follow the [User Apps instructions](https://github.com/SparcleHQ/bolt-apps/blob/ef14265c0bc314514f5bffd8a0f490b27ece7ab7/CONTRIBUTING.md#L26-L27). In Settings, look for Boltex Apps → Apps on this device, or Desktop App → User Apps on older builds. Use **Open folder**, place the YAML there and choose **Reload**. Read any review request before accepting. Launch `=release-window`.

1. Pick Node 20 in **Support**. Its LTS label can outlast community security support. **Draft ticket** prepares owner, CI, native module and rollback checks.
2. Use **Compare** to find a longer support window. Select Node 26, then open **Verify**. **Check target** leaves the official dates and decision for a reviewer.
3. Check the [Node release schedule](https://github.com/nodejs/Release#release-schedule). On December 19, 2026, the public feed put the Node 26 active end on October 27, 2027. The Node project listed October 20. Resolve conflicts and missing dates before approving a change.

The dashboard requests [public release metadata](https://endoflife.date/nodejs) over HTTPS every hour. It reads no local project, clipboard, account or secret. It can insert editable text, copy a date on request and open the fixed GitHub schedule. It never files a ticket or authorizes a cutover. The raw feed may lag Node. Some lines lack dates.

## Verification status

The app has passed offline listing, manifest and data checks. The declaration in the listing covers the dashboard target. It cannot establish desktop behavior. The [isolated Linux test](ci/README.md) checks the live service, two selected versions and their panels. Desktop results and reproducibility require a completed run and human review.

For an offline contract test run `python3 -I ci/test_contract.py`. It needs only the Python standard library. To check the dashboard with the [official CLI](https://github.com/SparcleHQ/bolt-apps), run `bolt-apps lint apps/release-window --allow-live` and `bolt-apps verify apps/release-window`.

OpenAI Codex helped design, implement and test this project. The desktop test is automated. Its Linux isolation and navigation code adapts [QZIRAN's earlier test harness](https://github.com/QZIRAN/peerstep-boltex/tree/main/ci). No Boltex binary or upstream toolkit is distributed here. See [LICENSE](LICENSE).
