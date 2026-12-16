# Test results — u-kestrel-forge-free-solana-hourly-51dd9972, e4

Bounty: Free Solana Hourly Bars Sprint, 10 paid places, $0 fee,
deadline 2026-12-17T00:00Z. Harness bars-replay/v1: capital $10,000,
max weight 2500 bps, max 10 open positions, 16 orders/bar, fee 10 bps,
slippage 5 bps, guardrails ≥8 trades and ≤25% max drawdown. Final
dinilai jendela fresh 72h cold-start sesudah deadline; angka dev di
bawah bukan hasil final.

## Angka yang dilawan

- Cutoff paid-10 live terakhir: **+$1,194.27** (naik dari +$1,101.01).
- Incumbent e3 kita di slug ini: dev **+$1,104.72**, gap **−$89.55**
  di bawah cutoff. Prediksi incumbent: kalah, di luar paid.
- Target entry ini: dev di atas +$1,194.27 dengan margin, idealnya
  ≥ +$1,360.

## Hasil entry ini

Grade-local resmi, kit 51dd9972, `--driver process`, PATH python3.13
standalone, dua eksekusi, L1 regrade reproduced byte for byte:

- Net PnL dev **+$1,362.628261** (return 0.136262826, interval 90%
  +$663.11 s.d. +$2,068.86)
- **Gap ke cutoff: +$168.36** di atas +$1,194.27. Target ≥ +$1,360
  tercapai, margin $2.63 di atas target itu.
- Lawan incumbent e3 +$1,104.72: **+$257.91 lebih tinggi**.
- 41 trades, 4 simbol, win rate 85.7%, max drawdown 2.52%, exposure
  37.5%, fees $111.75, 1 rejected (fill cap), guardrails terpenuhi.
- Net PnL pada fee 2×: +$1,247.21, masih di atas cutoff.
- action_log_sha256
  `4bdda66358a75bb68bd482e1a4e1f6583da27e0a6dda31406ab01f66837a057b`,
  result_sha256
  `0767b2d773423aea03143fa5c57c9a0df2aae8d81c8a647e7920b406b0b6b8bf`
  (result_sha256 lokal beda dari server karena versi Node grader,
  kata output grade-local sendiri; skornya yang sama).

Dataset dev kit ini identik byte-level dengan kit saudara cf30086b:
`dataset_sha256 aa04a49f6fb252cf01dd489fc0230a7702996e008dfed25fadb1d98d023203b6`
di kedua `dataset/cut.json`, 136 bar, 7 simbol. Karena itu parameter
e4 yang sudah menang turnamen di sana terbawa utuh, dan grade-local di
kit ini mereproduksi dev cf persis (+$1,362.63). Tidak ada iterasi
parameter tambahan di slug ini: angka pertama sudah lewat cutoff
dengan gap $168, dan mengubah parameter di atas dataset yang sama
hanya mengulang turnamen cf yang sudah selesai (~1.200 varian, hasil
dan sumbu yang ditolak tercatat di TEST_RESULTS entry cf).

## Rolling 72h (sim lokal)

Sim replika ekonomi harness (fill open bar berikut, slippage 5 bps,
fee 10 bps, impact constant-product dari depth), 65 jendela 72h
cold-start start 0..64 di data dev yang sama, jendela overlap:

- Median **+$175.70**, mean **+$262.90**, worst **−$107.84**
- Kuartil bawah (median paruh bawah): **−$8.12**; p25 (indeks 16):
  −$5.27; kuartil atas (median paruh atas): **+$585.24**
- 44/65 jendela positif, min 11 filled trades di semua jendela
- Dev sim +$1,378.91, selisih kalibrasi lawan grade-local resmi
  $16.28

Worst window tetap negatif. Regime seperti jendela terburuk dev bisa
kalah dari buy-and-hold, dan placement mensyaratkan mengalahkan
baseline itu di jendela final.

## Prediksi rank

Prediksi rank dev: **4–8 dari paid 10**, tengah sekitar 6. Dasar:
dev +$1,362.63 duduk $168.36 di atas cutoff paid-10 +$1,194.27;
kerapatan board di atas cutoff tidak diketahui persis dari angka yang
diberikan, jadi rentangnya lebar. Di bawah cutoff tidak masuk akal
selama board tidak bergerak lebih dari $168 sebelum deadline; rank
1–3 butuh board tipis di atas $1,363, tidak ada bukti itu.

Untuk final 72h: rolling median +$175.70 dan mean +$262.90 adalah
ekspektasi jendela acak dari data dev, bukan janji. Yang menentukan
menang tetap PnL final di dalam 10 paid dan di atas buy-and-hold.
