# The `bench_*.brep` models

`bench_ball_swung_*.brep`, `bench_coin_turned_*.brep` and `bench_meissner_*.brep`
are the arguments of three boolean operations of brep-bench
(https://github.com/bmander/brep-bench, at commit 51575ef), as its OCCT
implementation builds them for the cases

- `swept/ball-swung-across-its-own-center-line`,
- `swept/coin-turned-about-a-line-through-its-rim`,
- `boolean/meissner-body-round-a-corner`,

written out as BREP without change. The thickness suite makes the solids of two
more of its cases from their dimensions (`run_tests.py`, sec 124; no file):

- `fillet/rectangular-pyramid-all-edges`,
- `offset/tapered-block-shrunk-to-a-ridge`,

and a picture of sec 125 shows the solid of `offset/dumbbell-split`, made from
its dimensions as well.

brep-bench's harness, cases and implementations are licensed MIT OR Apache-2.0,
at the user's option; they are used here under the MIT license:

```
MIT License

Copyright (c) 2026 the brep-bench contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
