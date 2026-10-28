#!/bin/zsh
# One-pager build: stage art, then one PDF per variant, then a page-count check.
#   tools/one-pagers/build.sh podcast-guest          -> out/podcast-guest.pdf (the page's default variant)
#   tools/one-pagers/build.sh podcast-guest a b c    -> out/podcast-guest-a.pdf, -b.pdf, -c.pdf (page.html?v=a ...)
# The stage art query comes from the page's <meta name="stage">; hero.html draws it to img/stage-<page>.png.
D="${0:A:h}"; C="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"; P=$(mktemp -d)
N="$1"; shift; SRC="$D/$N.html"
[[ -f "$SRC" ]] || { echo "no such page: $SRC"; exit 1; }
Q=$(sed -nE 's/.*<meta name="stage" content="([^"]+)".*/\1/p' "$SRC" | sed 's/&amp;/\&/g')
H=$(echo "&$Q" | sed -E 's/.*&h=([0-9]+).*/\1/'); W=$(echo "&$Q" | sed -E 's/.*&w=([0-9]+).*/\1/')
F=(--headless=new --user-data-dir="$P" --hide-scrollbars --allow-file-access-from-files --virtual-time-budget=4000)
"$C" $F --force-device-scale-factor=2 --enable-unsafe-swiftshader --window-size=$W,$H --screenshot="$D/img/stage-$N.png" "file://$D/hero.html?$Q" 2>/dev/null
mkdir -p "$D/out"
VS=("$@"); (( $#VS )) || VS=("")
for v in "${VS[@]}"; do
  o="$D/out/$N${v:+-$v}.pdf"
  "$C" $F --no-pdf-header-footer --print-to-pdf="$o" "file://$SRC${v:+?v=$v}" 2>/dev/null
  python3 -I -c "
import re,sys;d=open(sys.argv[1],'rb').read();n=len(re.findall(rb'/Type\s*/Page[^s]',d))
print(sys.argv[1].split('/')[-1]+':',n,'page' if n==1 else 'pages  <-- should be 1, the page overflows')" "$o"
done
rm -rf "$P"
