# Subtitle fonts

`scripts/bootstrap.sh` downloads these files and registers this directory with
fontconfig through `~/.config/fontconfig/conf.d/60-recapforge.conf`.

| File | Version | Source | SHA-256 |
|---|---|---|---|
| Pyidaungsu-2.5.3_Regular.ttf | 2.053 | github.com/mcfnlp/Pyidaungsu @ ff1cd8d | df7106c15da76f6a24c10821b43da51f54961f6bc6791fb1fcf21c6c60bb2e10 |
| Pyidaungsu-2.5.3_Bold.ttf | 2.053 | github.com/mcfnlp/Pyidaungsu @ ff1cd8d | 6fd7f1d3f70c5cb9f663d46d7a940e18c2e9247acbed70ac8612239621586d8b |

## Licence

The font's own name table says: "This Font Software is licensed under the SIL
Open Font License, Version 1.1" (https://openfontlicense.org). Copyright (c) 2014
by MCF (Myanmar Computer Federation, http://www.mcf.org.mm). "Pyidaungsu" is a
trademark of MCF. The 2.5.3 folder of the upstream repository does not include a
separate OFL.txt. The earlier 1.5 and 2.0 folders do.

## Fallback

If Pyidaungsu cannot be fetched or fails its checksum, bootstrap writes `Padauk`
(from the apt package `fonts-sil-padauk`, OFL) to `selected-font.txt` and logs a
substitution warning. The renderer reads `selected-font.txt` and never picks a
font without Myanmar coverage.
