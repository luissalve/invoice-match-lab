<img src="https://raw.githubusercontent.com/luissalve/luissalve/main/assets/miami.jpg" width="100%" alt="A sound wave merges into the Miami skyline, reflected in the water at night.">

<h1 align="center">Invoice Match Lab</h1>

<p align="center">
  <strong>Reconcile incoming payments and explain which ones need a second look</strong><br>
  <a href="https://luissalve.github.io/invoice-match-lab/">Open the live report</a> &nbsp;·&nbsp; <a href="./reconcile.py">Matcher</a> &nbsp;·&nbsp;
  <a href="./samples/">Sample data</a> &nbsp;·&nbsp;
  <a href="./test_reconcile.py">Tests</a>
</p>

This Python matcher evaluates a batch of payments before proposing invoice matches. When payments compete for the same invoice, the matcher sends the conflict to review. Processing order cannot determine which payment gets the match.

[![The report explains why five payments need review and shows the three proposed matches.](./assets/preview.png)](https://luissalve.github.io/invoice-match-lab/)

## Try the sample

Open [index.html](./index.html) locally after downloading the repository, or regenerate the report with Python 3.11 or later. The demo runs offline with the standard library and synthetic data.

```sh
python reconcile.py
python -m unittest -v test_reconcile.MatchTests
```

Open `out/report.html` and filter by **Review**. Search for `Elm Studio` to see two payments that claim the same invoice. Both wait for review, even if you reverse the CSV rows. The same decisions, reasons and candidate IDs are in `out/results.json`.

| Sample result | Payments | Decision rule |
| --- | ---: | --- |
| Review | 5 | Multiple claims, conflicting details or a missing reference with plausible candidates |
| Unmatched | 1 | Unknown invoice ID or no plausible candidates |
| Proposed | 3 | Exactly one payment cites the invoice and the account, currency and amount all agree |

The ten payment rows include one repeated payment ID with identical details. It counts once. Conflicting versions of the same payment or duplicate invoice IDs stop the batch.

## Use another batch

```sh
python reconcile.py --invoices samples/invoices.csv --payments samples/payments.csv --out out/check
```

Supply both UTF-8 CSV files using the sample headers. Treat each invoice as open. IDs and accounts are case-sensitive after trimming. Only the payment reference can be blank. Enter positive USD, CAD or EUR amounts with up to 14 whole digits and two decimal places. The matcher compares integer cents.

The report never posts payments. It handles one batch at a time and keeps no history across runs. Partial payments, splits and currency conversion require manual review. Each successful run replaces the reports in the selected output directory. Keep private exports and reports outside public repositories.

---

[**Luis Monsalve**](https://github.com/luissalve) &nbsp;·&nbsp; [LinkedIn](https://www.linkedin.com/in/luissalve/) &nbsp;·&nbsp; [NovAIFlow](https://novaiflow.com/)
