<!-- SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors -->
<!-- SPDX-FileCopyrightText: 2020-2026 Royal College of Paediatrics and Child Health and the Digital Growth Charts documentation contributors -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->

# The WHO reference

How opengrowth calculates against the WHO growth standard and growth reference, as `rcpchgrowth` 4.6.6 does, and how a WHO result can differ from a UK-WHO result for the same child.

## Two datasets

- **The WHO Child Growth Standards (2006)** describe how children grow from birth to 5 years when their needs are met. opengrowth uses WHO's daily LMS tables, with a row for every day of life from birth to 1,856 days.
- **The WHO Growth Reference (2007)** runs from 5 to 19 years, with LMS values for each month: height and BMI to 19 years, and weight to 10.

UK-WHO uses the 2006 standard too, from 2 weeks to 4 years, and reads the same daily tables, which WHO distributes with its own software. So under 5 years a measurement on any day of life matches a row exactly and needs no interpolation, and the values are the ones WHO's software uses. Only the CDC reference reads WHO's earlier weekly and monthly tables, to 2 years.

## Where the datasets meet

WHO's software for the two datasets, `anthro` and `anthroplus`, disagrees slightly at 5 years. For boys' height, the 2006 standard's median at 1,826 days is 109.9593 cm, and the 2007 reference's at 60 months is 109.7265 cm, 0.23 cm less. The published tables of the 2007 reference begin at 61 months, so its 60-month row looks like an extension added for continuity rather than data.

opengrowth, like `rcpchgrowth`, uses the 2006 standard up to and including 1,856 days, about 61 months, and the 2007 reference after that. So there is no step at exactly 5 years: the change comes where the 2007 tables begin. RCPCH reported the difference to WHO as [anthro issue 64](https://github.com/WorldHealthOrganization/anthro/issues/64).

`anthroplus` uses the 2007 reference from 60 months, so from 1,827 to 1,856 days its SDS differ from opengrowth's by up to 0.09 for height, 0.10 for weight, and 0.15 for BMI within 2 SD of the median, and by more further out.

## Beyond 3 SD

WHO restricts the LMS method in the tails, for weight and BMI at every age, and for every measurement under 5 years. A measurement beyond 3 SD gets its SDS by extending linearly from 3 SD: each further SD spans the measurement distance between 2 and 3 SD, or between -2 and -3 SD below the median. WHO's [computation guide](https://cdn.who.int/media/docs/default-source/child-growth/growth-reference-5-19-years/computation.pdf) gives the rule.

The rule applies only in one direction, from a measurement to its SDS. Chart lines, calculated from an SDS to a measurement, use the plain LMS formula, because WHO's published centile tables do, even at the 0.1st and 99.9th centiles, 3.09 SD from the median. So a measurement taken from a weight or BMI line drawn beyond 3 SD, such as the 99.9th and 99.99th centiles of the eighty-five-percent collection, does not calculate back to exactly that line's SDS.

WHO's SD tables, though, follow the restricted rule: their weight and BMI lines at -4 and 4 SD are spaced as the SDS calculation spaces them. So a weight or BMI line asked for by SDS beyond 3 SD is not WHO's, by up to 10.4 kg/m² for BMI at 4 SD: a 13-year-old boy on opengrowth's 4 SD BMI line gets an SDS of 5.50, where one on WHO's gets 4.00. This is `rcpchgrowth`'s deliberate behaviour, which opengrowth keeps until it has been reviewed clinically ([Differences](../differences.md#rcpch-behaviour-that-opengrowth-keeps)).

## Lying or standing

WHO measures length lying down before 2 years and height standing from 2 years, and converts a measurement taken the other way by 0.7 cm. opengrowth, like `rcpchgrowth`, has no input for the measuring position: it assumes the position WHO expects at the child's age, and never applies the conversion. The independent audit below lists this as a low-severity design limitation. An optional measuring-position input may be added.

## Between the table's ages

WHO's SDS lookups interpolate linearly between table ages, as WHO's software does, but the measurement at an SDS, for a centile line, interpolates cubically where it can, as for the other references. So between table ages the two directions are not exact inverses. Under 5 years every day has a row, so this matters only from 5 years, between the 2007 reference's monthly rows. It is `rcpchgrowth`'s behaviour, which opengrowth keeps ([Differences](../differences.md#rcpch-behaviour-that-opengrowth-keeps)).

## How WHO results differ from UK-WHO

Both references read the WHO 2006 standard's daily tables, so from 2 weeks after term to 4 years a child born at 40 weeks gets the same SDS from each, except for weight and BMI beyond 3 SD. There the WHO reference uses WHO's restricted method and UK-WHO the LMS formula, and at 3.5 SD by the LMS formula the two differ by up to 0.09. The references also differ in two other ways. Until 2 weeks after term, UK-WHO uses UK90, while the WHO reference uses the WHO standard and has no data before term. And they correct ages differently: WHO follows the term rule, and UK-WHO corrects every gestation ([Ages and gestation](ages.md#which-ages-each-reference-corrects)).

UK-WHO once read the 2006 standard from WHO's weekly and monthly tables, interpolating cubically between their rows. When `rcpchgrowth` moved it to the daily tables, 18 of the 4,002 test cases generated by Tim Cole's R implementation of UK-WHO changed by more than 0.001 SD, by up to 0.0115, mostly within 5 months of the due date and in babies born before 37 weeks or after 42. Prof Tim Cole compared the LMS values and confirmed that these are expected differences, not errors, and `rcpchgrowth` removed the 18 cases from its validation file. opengrowth's results for the 18 are identical to `rcpchgrowth`'s, and it agrees with the remaining 3,984 to within 0.001 SD.

## How it is checked

- `rcpchgrowth`'s tests compare its WHO SDS with those of WHO's `anthro` software for 192 cases under 2 years, the largest difference being 1.1 × 10⁻⁶, and its centile lines with WHO's published centile curves at 123,061 points, within 0.1%.
- opengrowth runs on the same 192 cases, and on `rcpchgrowth`'s other WHO validation set of 800 measurements from 2 to 18 years, on every change. Each of its SDS equals the SDS WHO's method gives from WHO's own tables to within 10⁻⁹, and so differs from the SDS the measurement was generated at by no more than the measurement's rounding allows, at most 5.3 × 10⁻⁵.
- An independent audit of open-source WHO growth standard calculators, in December 2026, checked `rcpchgrowth` against WHO's own tables. Every supported value was within 10⁻¹¹ of WHO's wherever the measuring position matched the child's age, and every daily row of the 2006 standard matched WHO's but one: girls' height at day 1,827 held the boys' values. `rcpchgrowth` 4.6.6 corrected that row, and on 4.6.6 the audit's 26,122 test cases changed only there. opengrowth uses the corrected table, and since its WHO results are identical to `rcpchgrowth`'s, the audit's result applies to them ([findings](https://github.com/Frostbyrne/growth-zscore-audit/blob/1a30089b5c09682a449190a942a0f6b20e0e420c/verification/py-rcpchgrowth/FINDINGS.md), [rerun on 4.6.6](https://github.com/rcpch/rcpchgrowth-python/issues/136#issuecomment-7490119235)).
- opengrowth itself runs on the audit's 26,122 test cases on every change, and its SDS are compared with those of WHO's own `anthro` software, as the audit ran it. All 92,315 that both calculate for a child measured in the position WHO expects at their age agree to the 2 decimal places `anthro` gives, and each of the other 1,702 agrees once converted by 0.7 cm. `anthro` gives nothing from 60 months, so the last 30 days of the 2006 standard are checked instead by the comparison with `anthroplus` and the table checks below ([conformance](https://github.com/ohtf/opengrowth/blob/main/conformance/README.md#calculations-against-independent-implementations)).
- `anthro`'s own functions are also run with their SDS unrounded, at every day from birth to 1,826 days, at SDS from -4.5 to 4.5, and opengrowth's SDS are compared with them on every change. All 14,616 agree to within 10⁻¹², as both read the same daily rows by the same method.
- From 5 to 19 years, opengrowth's SDS are compared on every change with those of WHO's own `anthroplus` software, run unrounded, at every month of the 2007 reference, at SDS from -5 to 5. All 16,494 that both calculate from the 2007 reference agree to within 10⁻⁹. From 1,827 to 1,856 days, where `anthroplus` uses the 2007 reference and opengrowth the 2006 standard, each differs from `anthroplus`'s by exactly what WHO's two tables give ([conformance](https://github.com/ohtf/opengrowth/blob/main/conformance/README.md#calculations-against-independent-implementations)).
- Every row of opengrowth's WHO tables is checked against WHO's own publications on every change: its `anthro` and `anthroplus` software, and its expanded, weekly, and monthly tables. All 15,958 rows equal WHO's, apart from four head circumference S values, in the earlier infant table that the CDC reference uses, which are given to four places where WHO gives five, and which no calculation reads. Every row's age is WHO's too, apart from day 1,827's, which the 2 to 5 years table, like `rcpchgrowth`'s, gives as 5.0021 years where its other rows give ten places. A whole-day age still finds that row, so no SDS changes, but chart lines at 5.0 years interpolate through it and move by up to 0.00011 cm ([conformance](https://github.com/ohtf/opengrowth/blob/main/conformance/README.md#reference-tables-against-their-sources)).
- opengrowth's WHO chart lines are compared on every change with the lines WHO publishes, at each SD from -4 to 4 and at WHO's 15 centiles from the 0.1st to the 99.9th: 33,264 points. Each equals the line calculated from WHO's own tables by opengrowth's method to within its 4 decimal places. Against WHO's own lines, the differences are those described above: the SD lines beyond 3 SD, the 70 points at 5.0 years that day 1,827's age moves by more than the rounding, and on centile lines, by up to 0.0006, opengrowth's rounding of each centile's SDS to 4 places before drawing it, as `rcpchgrowth` does ([conformance](https://github.com/ohtf/opengrowth/blob/main/conformance/README.md#calculations-against-independent-implementations)).
- opengrowth's WHO responses are identical, outside provenance, to the RCPCH server's for 5,791 of 5,793 captured calculation requests, the other two being [listed fixes](../differences.md#fixes-where-the-rcpch-server-fails), and for every captured chart and fictional child request. Named-format charts are compared with the server's chart files once its own engine has regenerated them, since the files it serves are out of date ([Differences](../differences.md#named-format-charts-are-calculated)).

## Where the data come from

RCPCH generated the WHO tables in `rcpchgrowth` from WHO's R packages, [anthro](https://github.com/WorldHealthOrganization/anthro) for birth to 5 years and [anthroplus](https://github.com/WorldHealthOrganization/anthroplus) for 5 to 19, using its own branches of them, [`rcpch/anthro`](https://github.com/rcpch/anthro/tree/z-to-measurement) and [`rcpch/anthroplus`](https://github.com/rcpch/anthroplus/tree/precision), which add the measurement at an SDS and control over the precision of SDS values. opengrowth embeds the tables as published in `rcpchgrowth` 4.6.6: `who-2006-infant`, birth to 2 years, `who-2006-child`, 2 to 5 years, and `who-2007-child`, 5 to 19 years, each with its checksum in `opengrowth data manifest`. 4.6.6 corrected one row of `who-2006-child`, the girls' height at day 1,827, which had held the boys' values since 4.5.0 ([Reference tables](reference-data.md#corrected-tables)).

!!! info "Adapted from the RCPCH Digital Growth Charts documentation"

    This page adapts [WHO Reference Implementation](https://growth.rcpch.ac.uk/developer/who-reference-implementation/), CC BY-SA 4.0, copyright 2020-2026 the Royal College of Paediatrics and Child Health and the documentation's [contributors](../about/acknowledgements.md#the-documentation). It is rewritten for opengrowth, with the interpolation in each direction and opengrowth's own checks added, and corrected in two details against `rcpchgrowth` 4.6.6's code and test files: its UK-WHO reads the same daily tables as its WHO reference, and the 18 changed test cases include babies born at term and after 42 weeks.
