# Release Window

Node.js maintainers can compare support windows and draft an upgrade ticket.

In Boltex 0.1.186 or later, open Settings → Desktop App → User Apps → Open folder. Place `utilities/release-window.yaml` there. Type `=release-window` and press Enter.

1. Pick Node 20 and choose **Draft ticket**. The December 2026 feed puts its security end at 2026-04-30. Prioritize migration even though the line carries an LTS label.
2. In **Compare**, find an LTS line with EOL false and longer support. Select Node 26 and choose **Check target**. Its reported security end is 2029-04-30.
3. Open **Verify** and **Node schedule**. Brackets show feed estimates. Blank or null means unknown. Hold cutover until you resolve conflicts, enter [official dates](https://github.com/nodejs/Release#release-schedule), review CI and rollback evidence and record a decision.

The dashboard requests [public Node data](https://endoflife.date/nodejs) hourly over HTTPS. Use EOL for community security support. No local scripts, keys, project reads or private queries. Actions insert editable text, allow copying a date or open GitHub. Nothing files a ticket.

AI assisted with design, implementation and offline checks. The listing test declares the live target only.
