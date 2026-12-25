#!/bin/sh
# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
# Cut the WGPB file into pieces of 5,000,000 lines (at line ends, nothing changed) in data/wgpb/pieces, and show
# that the pieces put together are the file. For importing a folder of files where a store asks for that.
cd ~/trigraph/benchmark/data/wgpb
rm -rf pieces && mkdir pieces && cd pieces
split -l 5000000 -a 2 ../wikidata-wcg-filtered.valid.nt part-
for f in part-??; do mv "$f" "$f.nt"; done
echo "pieces: $(ls | wc -l | tr -d ' ')"
echo "together: $(cat part-*.nt | shasum -a 256 | cut -c1-16)   the file: $(shasum -a 256 ../wikidata-wcg-filtered.valid.nt | cut -c1-16)"
du -sh . | cut -f1
