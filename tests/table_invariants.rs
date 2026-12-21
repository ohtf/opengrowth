// SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
// SPDX-License-Identifier: AGPL-3.0-or-later

#![cfg(feature = "embedded-data")]

//! Checks of every embedded reference table that need no outside source
//! (`R61`, CAPA #3). Either check would have caught the WHO row that held
//! the boys' values (hazard #2), as the last tests show.
//!
//! - **Copies.** No row is identical, in L, M, and S, to the other sex's row
//!   at the same age in the same table.
//! - **Smoothness.** Each interior row's L, M, and S is compared with the
//!   cubic through the two rows either side, and the deviation converted to
//!   the SDS error it would cause: for M, `dM / (M S)`; for S and L, at
//!   2 SD, `2 dS / S` and `2 S dL`. A deviation is a finding when it exceeds
//!   all of 0.05 SD; the rounding the table's precision allows, 1.5 units in
//!   the last decimal place it gives; and six times the same column's
//!   deviation at the interior rows three away, which the row cannot
//!   influence, so that a table's own curvature excuses itself.
//!
//! The thresholds were set by evaluating the rule on the current tables (no
//! findings; the largest deviation it must leave is 0.045 SD, CDC infant
//! length at 1.5 months, which matches CDC's own file), on `rcpchgrowth`
//! 4.6.5 (its day-1827 row, 0.114 SD in M and 0.061 in S), and on injected
//! errors: a 1% error in M is caught at 94% or more of interior rows, and a
//! 5% error in S at 95% or more. Errors smaller than 0.05 SD, and the first
//! and last two rows, where the curve is an extrapolation, are left to the
//! checks against each table's published source (`s/check-table-sources`).

use std::fs;
use std::path::{Path, PathBuf};

use opengrowth::store::ReferenceStore;
use opengrowth::{LmsPoint, MeasurementMethod, ReferenceData, Sex, TableId};

/// The smallest SDS error a smoothness finding needs.
const FLOOR_SDS: f64 = 0.05;
/// How many times a row's deviation must exceed its comparison rows'.
const COMPARISON_FACTOR: f64 = 6.0;
/// The rounding allowed, in units of the last decimal place given.
const ROUNDING_UNITS: f64 = 1.5;

/// One table of a store: a source, a measurement, and a sex.
struct Table<'a> {
    id: TableId,
    method: MeasurementMethod,
    sex: Sex,
    points: &'a [LmsPoint],
}

fn tables(store: &ReferenceStore) -> Vec<Table<'_>> {
    let mut out = Vec::new();
    for id in TableId::ALL {
        for method in MeasurementMethod::ALL {
            for sex in [Sex::Male, Sex::Female] {
                if let Ok(table) = store.table(id, method, sex) {
                    out.push(Table {
                        id,
                        method,
                        sex,
                        points: table.points(),
                    });
                }
            }
        }
    }
    out
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Column {
    L,
    M,
    S,
}

const COLUMNS: [Column; 3] = [Column::L, Column::M, Column::S];

fn value(point: &LmsPoint, column: Column) -> f64 {
    match column {
        Column::L => point.l,
        Column::M => point.m,
        Column::S => point.s,
    }
}

/// Decimal places in the shortest representation of `x`, which for a value
/// read from a table is the number of places the table gives.
fn decimals(x: f64) -> i32 {
    let text = format!("{x}");
    text.split_once('.').map_or(0, |(_, fraction)| {
        i32::try_from(fraction.len()).unwrap_or(i32::MAX)
    })
}

/// The cubic through four points, at `x`.
fn cubic(xs: [f64; 4], ys: [f64; 4], x: f64) -> f64 {
    let mut total = 0.0;
    for j in 0..4 {
        let mut weight = 1.0;
        for k in 0..4 {
            if k != j {
                weight *= (x - xs[k]) / (xs[j] - xs[k]);
            }
        }
        total += weight * ys[j];
    }
    total
}

/// One column's deviation at an interior row.
#[derive(Debug, Clone, Copy)]
struct Deviation {
    predicted: f64,
    /// The SDS error the deviation causes.
    sds: f64,
    /// The SDS error the table's rounding can cause.
    rounding_sds: f64,
}

fn deviations(points: &[LmsPoint], i: usize) -> [Deviation; 3] {
    let near = [i - 2, i - 1, i + 1, i + 2];
    let ages = near.map(|j| points[j].age);
    let predict = |column| cubic(ages, near.map(|j| value(&points[j], column)), points[i].age);
    let (m, s) = (predict(Column::M), predict(Column::S));
    COLUMNS.map(|column| {
        let scale = match column {
            Column::M => 1.0 / (m * s),
            Column::S => 2.0 / s,
            Column::L => 2.0 * s,
        };
        let places = near
            .iter()
            .chain([&i])
            .map(|&j| decimals(value(&points[j], column)))
            .max()
            .expect("five rows");
        let predicted = predict(column);
        Deviation {
            predicted,
            sds: (value(&points[i], column) - predicted).abs() * scale,
            rounding_sds: ROUNDING_UNITS * 10f64.powi(-places) * scale,
        }
    })
}

/// Rows of `table` whose L, M, or S strays from its neighbours' curve.
fn smoothness_findings(table: &Table) -> Vec<String> {
    let points = table.points;
    let n = points.len();
    if n < 7 {
        return Vec::new();
    }
    let interior = 2..n - 2;
    let all: Vec<Option<[Deviation; 3]>> = (0..n)
        .map(|i| interior.contains(&i).then(|| deviations(points, i)))
        .collect();
    let mut findings = Vec::new();
    for i in interior {
        let own = all[i].expect("an interior row");
        for (k, column) in COLUMNS.into_iter().enumerate() {
            let comparison = [i.checked_sub(3), Some(i + 3)]
                .into_iter()
                .flatten()
                .filter_map(|j| all.get(j).copied().flatten())
                .map(|d| d[k].sds)
                .reduce(f64::max);
            let Some(comparison) = comparison else {
                continue;
            };
            let d = own[k];
            let limit = FLOOR_SDS
                .max(d.rounding_sds)
                .max(COMPARISON_FACTOR * comparison);
            if d.sds > limit {
                findings.push(format!(
                    "{} {} {}s at {:.4} years: {column:?} {} is {:.3} SD from the curve through its neighbours ({:.5}); the limit there is {:.3}",
                    table.id.as_str(),
                    table.method,
                    table.sex,
                    points[i].age,
                    value(&points[i], column),
                    d.sds,
                    d.predicted,
                    limit
                ));
            }
        }
    }
    findings
}

/// Rows identical in L, M, and S to the other sex's row at the same age.
fn copied_rows(male: &Table, female: &Table) -> Vec<String> {
    female
        .points
        .iter()
        .filter(|f| {
            male.points.iter().any(|m| {
                m.age == f.age
                    && COLUMNS
                        .iter()
                        .all(|&column| value(m, column) == value(f, column))
            })
        })
        .map(|p| {
            format!(
                "{} {} at {:.4} years: L {}, M {}, S {} for both sexes",
                female.id.as_str(),
                female.method,
                p.age,
                p.l,
                p.m,
                p.s
            )
        })
        .collect()
}

fn copy_findings(store: &ReferenceStore) -> Vec<String> {
    let all = tables(store);
    let mut findings = Vec::new();
    for male in all.iter().filter(|t| t.sex == Sex::Male) {
        if let Some(female) = all
            .iter()
            .find(|t| t.id == male.id && t.method == male.method && t.sex == Sex::Female)
        {
            findings.extend(copied_rows(male, female));
        }
    }
    findings
}

fn assert_none(findings: &[String], what: &str) {
    assert!(
        findings.is_empty(),
        "{} {what}:\n{}",
        findings.len(),
        findings.join("\n")
    );
}

#[test]
fn no_row_is_a_copy_of_the_other_sexs_row() {
    let store = ReferenceStore::embedded().expect("embedded tables");
    assert_none(&copy_findings(&store), "rows copied from the other sex");
}

#[test]
fn every_interior_row_lies_on_its_neighbours_curve() {
    let store = ReferenceStore::embedded().expect("embedded tables");
    let all = tables(&store);
    // Every source, measurement, and sex with data. A new table raises it;
    // a table the loader drops would lower it.
    assert_eq!(all.len(), 79, "tables checked");
    let findings: Vec<String> = all.iter().flat_map(smoothness_findings).collect();
    assert_none(&findings, "rows off their neighbours' curve");
}

/// The checks must be able to fail on every table, not only pass.
#[test]
fn both_checks_catch_errors_injected_into_every_table() {
    let store = ReferenceStore::embedded().expect("embedded tables");
    let all = tables(&store);
    let mut missed = Vec::new();
    for table in all.iter().filter(|t| t.points.len() >= 8) {
        let middle = table.points.len() / 2;
        let mut points = table.points.to_vec();
        points[middle].m *= 1.02;
        let mutated = Table {
            points: &points,
            ..*table
        };
        if smoothness_findings(&mutated).is_empty() {
            missed.push(format!(
                "smoothness missed a 2% error in M at {} {} {}s, {:.4} years",
                table.id.as_str(),
                table.method,
                table.sex,
                table.points[middle].age
            ));
        }
        if table.sex == Sex::Female
            && let Some(male) = all
                .iter()
                .find(|t| t.id == table.id && t.method == table.method && t.sex == Sex::Male)
            && let Some(twin) = male
                .points
                .iter()
                .find(|p| p.age == table.points[middle].age)
        {
            let mut points = table.points.to_vec();
            points[middle] = *twin;
            let mutated = Table {
                points: &points,
                ..*table
            };
            if copied_rows(male, &mutated).len() != 1 {
                missed.push(format!(
                    "the copy check missed a copied row at {} {}, {:.4} years",
                    table.id.as_str(),
                    table.method,
                    twin.age
                ));
            }
        }
    }
    assert_none(&missed, "injected errors missed");
}

/// A scratch directory, removed when the test ends, whether it passes or
/// fails.
struct Scratch(PathBuf);

impl std::ops::Deref for Scratch {
    type Target = Path;
    fn deref(&self) -> &Path {
        &self.0
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

/// A fresh scratch directory unique to this test, with a `who` directory.
fn scratch(name: &str) -> Scratch {
    let dir = std::env::temp_dir().join(format!(
        "opengrowth-invariants-{name}-{}",
        std::process::id()
    ));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(dir.join("who")).expect("scratch directory");
    Scratch(dir)
}

/// CAPA #3's test of effectiveness: `rcpchgrowth` 4.6.5's WHO 2006 child
/// table, rebuilt by giving the current file's day-1827 girls' height row
/// back the boys' values, fails both checks at that row and nowhere else.
#[test]
fn both_checks_find_the_row_that_held_the_boys_values_in_rcpchgrowth_4_6_5() {
    let current = fs::read_to_string(
        Path::new(env!("CARGO_MANIFEST_DIR")).join("data/who/who_children.json"),
    )
    .expect("data/who/who_children.json");
    let corrected = "\"M\": 109.4362,\n          \"S\": 0.04347";
    assert_eq!(current.matches(corrected).count(), 1);
    let old = current.replace(corrected, "\"M\": 109.9773,\n          \"S\": 0.04214");
    let dir = scratch("4.6.5");
    fs::write(dir.join("who/who_children.json"), old).expect("write the 4.6.5 table");
    // The 4.6.5 file is a superseded version, so it still loads.
    let store = ReferenceStore::load_dir(&dir).expect("the 4.6.5 table loads");

    let girls = tables(&store)
        .into_iter()
        .find(|t| t.method == MeasurementMethod::Height && t.sex == Sex::Female)
        .expect("girls' height");
    let smooth = smoothness_findings(&girls);
    assert_eq!(smooth.len(), 2, "{smooth:#?}");
    assert!(
        smooth[0].contains("at 5.0021 years: M 109.9773"),
        "{smooth:#?}"
    );
    assert!(
        smooth[1].contains("at 5.0021 years: S 0.04214"),
        "{smooth:#?}"
    );

    let copies = copy_findings(&store);
    assert_eq!(copies.len(), 1, "{copies:#?}");
    assert!(copies[0].contains("height at 5.0021 years"), "{copies:#?}");
}
