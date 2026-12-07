// SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
// SPDX-License-Identifier: AGPL-3.0-or-later

//! The checksum manifest: every table opengrowth knows how to use, where it
//! comes from, and what it is allowed to contain.
//!
//! The manifest holds metadata and SHA-256 digests. The values themselves
//! are in `data/`, embedded by the `embedded-data` feature, or imported.
//! A table is used only if its digest matches exactly, so an edited, truncated,
//! or substituted table is refused rather than silently used (SAFETY.md,
//! "Wrong or corrupted user-supplied reference data").
//!
//! Digests are of the files distributed in the `rcpchgrowth` 4.6.6 wheel on
//! PyPI, which are byte-identical to the same files in the upstream
//! repository at that release. Users who hold the data under their own
//! terms can point opengrowth at that package's `data_tables` directory.
//!
//! A corrected table takes a new digest, and its entry lists the old one as
//! [`Superseded`]. A file with a superseded digest still loads, with a
//! warning, for at least one minor release, so a deployment can upgrade the
//! binary and its imported data separately (`spec/versioning.md` section 5).

use crate::TableId;

/// Redistribution status of a table, as far as it is currently known.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Terms {
    /// Redistribution or production use is not yet licensed (`spec/queries.md` Q1).
    Restricted {
        /// Who owns the data.
        owner: &'static str,
        /// Why it is restricted.
        note: &'static str,
    },
    /// Terms not yet recorded. Treated as restricted until `R2` records them.
    Unrecorded {
        /// What is known so far.
        note: &'static str,
    },
}

impl Terms {
    /// Short label for status output.
    #[must_use]
    pub const fn label(self) -> &'static str {
        match self {
            Self::Restricted { .. } => "restricted",
            Self::Unrecorded { .. } => "terms unrecorded",
        }
    }
}

/// One expected source file.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TableSource {
    /// Which table this file provides.
    pub id: TableId,
    /// Path relative to the reference-data directory, using `/`.
    pub file: &'static str,
    /// Lowercase hex SHA-256 of the exact file contents.
    pub sha256: &'static str,
    /// Human-readable description.
    pub title: &'static str,
    /// Where the verified copy was obtained.
    pub origin: &'static str,
    /// Redistribution status.
    pub terms: Terms,
    /// Earlier versions, which still load, with a warning.
    pub superseded: &'static [Superseded],
}

/// An earlier version of a table, replaced by a corrected one.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Superseded {
    /// Lowercase hex SHA-256 of the earlier file.
    pub sha256: &'static str,
    /// Where that version was obtained.
    pub origin: &'static str,
    /// Why it was replaced.
    pub reason: &'static str,
}

/// Which version of its table a file is.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TableVersion {
    /// The version the manifest names as current.
    Current,
    /// An earlier version, replaced by the current one.
    Superseded(&'static Superseded),
}

impl TableSource {
    /// Which version of this table a file with `digest` is, if either.
    #[must_use]
    pub fn version(&self, digest: &str) -> Option<TableVersion> {
        if digest == self.sha256 {
            return Some(TableVersion::Current);
        }
        self.superseded
            .iter()
            .find(|s| s.sha256 == digest)
            .map(TableVersion::Superseded)
    }

    /// The digest of `version` of this table.
    #[must_use]
    pub const fn sha256_of(&self, version: TableVersion) -> &'static str {
        match version {
            TableVersion::Current => self.sha256,
            TableVersion::Superseded(old) => old.sha256,
        }
    }
}

const UK90_TERMS: Terms = Terms::Restricted {
    owner: "UK Research and Innovation (formerly the Medical Research Council)",
    note: "embedded for pre-alpha research and development only; production use awaits a UKRI licence (spec/queries.md Q1)",
};

const WHO_TERMS: Terms = Terms::Unrecorded {
    note: "described upstream as open data; terms to be recorded in R2",
};

const CDC_TERMS: Terms = Terms::Unrecorded {
    note: "CDC 2000 growth charts, a US federal government work (CDC National Center for Health Statistics); terms to be recorded in R2",
};

const TURNER_TERMS: Terms = Terms::Unrecorded {
    note: "Lyon, Preece and Grant 1985; owner and terms to be recorded in R2",
};

const TRISOMY_21_TERMS: Terms = Terms::Unrecorded {
    note: "Styles, Cole, Dennis and Preece 2002, BMI 2013; owner and terms to be recorded in R2",
};

const TRISOMY_21_AAP_TERMS: Terms = Terms::Unrecorded {
    note: "Zemel and others 2015, American Academy of Pediatrics; owner and terms to be recorded in R2",
};

const ORIGIN: &str = "rcpchgrowth 4.6.6 (PyPI), rcpchgrowth/data_tables";

const WHO_2006_CHILD_SUPERSEDED: &[Superseded] = &[Superseded {
    sha256: "cf92ceeae7a519c26b85681c38585908277da168dad700af262d4b296b007e6d",
    origin: "rcpchgrowth 4.6.5 (PyPI), rcpchgrowth/data_tables",
    reason: "its girls' height row at day 1827 holds the boys' values \
             (https://github.com/ohtf/opengrowth/issues/2)",
}];

/// Every table opengrowth can load.
pub const MANIFEST: &[TableSource] = &[
    TableSource {
        id: TableId::Uk90Preterm,
        file: "uk90_preterm.json",
        sha256: "fcd126301d8fb961e3006b828688022ce950f085b0ec1d877a40c8f6df21f3ef",
        title: "UK90 preterm and neonatal, 23 to 42 weeks gestation",
        origin: ORIGIN,
        terms: UK90_TERMS,
        superseded: &[],
    },
    TableSource {
        id: TableId::Who2006Infant,
        file: "who/who_infants.json",
        sha256: "c23dff79e6d83e2d474ac6856d57e25e6e88350b1a08a0a0268b7c9595c9026c",
        title: "WHO 2006 growth standard, birth to 2 years, daily",
        origin: ORIGIN,
        terms: WHO_TERMS,
        superseded: &[],
    },
    TableSource {
        id: TableId::Who2006Child,
        file: "who/who_children.json",
        sha256: "825e1e174887c6e4aaa23cc6db235da20702f5f8804f213b629c45d18cea5721",
        title: "WHO 2006 growth standard, 2 to 5 years, daily",
        origin: ORIGIN,
        terms: WHO_TERMS,
        superseded: WHO_2006_CHILD_SUPERSEDED,
    },
    TableSource {
        id: TableId::Uk90Child,
        file: "uk90_child.json",
        sha256: "4a6f4e9f258e57682224bdbb03dec151219bb52c5dee181b483745f60fe87441",
        title: "UK90, 4 to 20 years",
        origin: ORIGIN,
        terms: UK90_TERMS,
        superseded: &[],
    },
    TableSource {
        id: TableId::Who2007Child,
        file: "who/who_2007_children.json",
        sha256: "0d1de5f761aa47020bfa9d194fa38dffd20eaa79e882a9436a75f322b49f6139",
        title: "WHO 2007 growth reference, 5 to 19 years, monthly",
        origin: ORIGIN,
        terms: WHO_TERMS,
        superseded: &[],
    },
    TableSource {
        id: TableId::Who2006InfantPre2025,
        file: "who/pre_2025/who_infants.json",
        sha256: "4f8b3e3d1dc9eed9baf2ce9265ea836e0d033614c101f0325d4d7753996f044e",
        title: "WHO 2006 growth standard, birth to 2 years, the earlier table the CDC reference uses",
        origin: ORIGIN,
        terms: WHO_TERMS,
        superseded: &[],
    },
    TableSource {
        id: TableId::CdcInfant,
        file: "cdc_infants.json",
        sha256: "c0b0556d48e33b6d6f3c6f5d455ed672739089a7fbf0075a257886da48a40b36",
        title: "CDC infant, birth to 3 years (head circumference to 3 years)",
        origin: ORIGIN,
        terms: CDC_TERMS,
        superseded: &[],
    },
    TableSource {
        id: TableId::CdcChild,
        file: "cdc2-20.json",
        sha256: "6284ddf33ac305047f5ddb3f4d68c418c025dcb9e070ddcc3e23bff6880a58ef",
        title: "CDC 2000, 2 to 20 years, with the extended-BMI sigma",
        origin: ORIGIN,
        terms: CDC_TERMS,
        superseded: &[],
    },
    TableSource {
        id: TableId::Turner,
        file: "turner.json",
        sha256: "d6f6951c24864cbcec4a07e5b64066cf5f74469dacf8390e8cba75a91aa78348",
        title: "UK Turner syndrome reference, girls' height, 1 to 20 years (Lyon, Preece and Grant, 1985)",
        origin: ORIGIN,
        terms: TURNER_TERMS,
        superseded: &[],
    },
    TableSource {
        id: TableId::Trisomy21,
        file: "trisomy_21.json",
        sha256: "a04d1657c72a987baf4e222336092f1697b5160ada39ce069d424a15a7325b14",
        title: "UK Down syndrome reference, birth to 20 years (Styles, Cole, Dennis and Preece, 2002; BMI 2013)",
        origin: ORIGIN,
        terms: TRISOMY_21_TERMS,
        superseded: &[],
    },
    TableSource {
        id: TableId::Trisomy21AapInfant,
        file: "trisomy_21_aap_infants.json",
        sha256: "ea90535df4c4aa8badbb58c6f39f5f957f8f1f202663aaa5c09af08034690781",
        title: "AAP Down syndrome growth charts, birth to 3 years (Zemel and others)",
        origin: ORIGIN,
        terms: TRISOMY_21_AAP_TERMS,
        superseded: &[],
    },
    TableSource {
        id: TableId::Trisomy21AapChild,
        file: "trisomy_21_aap_children.json",
        sha256: "a388c04f0031812ad1078daca13acb5138185cf817e3a63400472950fd05c0cb",
        title: "AAP Down syndrome growth charts, 2 to 20 years (Zemel and others)",
        origin: ORIGIN,
        terms: TRISOMY_21_AAP_TERMS,
        superseded: &[],
    },
];

/// The manifest entry for a table.
///
/// # Panics
///
/// If a [`TableId`] has no manifest entry, which the registry test rules out.
#[must_use]
pub fn source(id: TableId) -> &'static TableSource {
    MANIFEST
        .iter()
        .find(|s| s.id == id)
        .expect("every TableId has a manifest entry")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn registry_every_table_has_provenance_terms_and_a_digest() {
        let listed: Vec<_> = MANIFEST.iter().map(|s| s.id).collect();
        assert_eq!(
            listed,
            TableId::ALL,
            "the manifest lists every table once, in order"
        );
        let is_digest = |d: &str| {
            d.len() == 64
                && d.bytes()
                    .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
        };
        let mut digests: Vec<&str> = Vec::new();
        for id in TableId::ALL {
            let entry = source(id);
            match entry.terms {
                Terms::Restricted { owner, note } => {
                    assert!(!owner.is_empty() && !note.is_empty(), "{id}");
                }
                Terms::Unrecorded { note } => assert!(!note.is_empty(), "{id}"),
            }
            assert!(is_digest(entry.sha256), "{id}");
            digests.push(entry.sha256);
            for old in entry.superseded {
                assert!(is_digest(old.sha256), "{id}");
                assert!(!old.origin.is_empty() && !old.reason.is_empty(), "{id}");
                digests.push(old.sha256);
            }
            assert!(!entry.title.is_empty() && !entry.origin.is_empty(), "{id}");
            assert!(
                !entry.file.starts_with('/') && !entry.file.contains(".."),
                "{id}"
            );
        }
        let count = digests.len();
        digests.sort_unstable();
        digests.dedup();
        assert_eq!(
            digests.len(),
            count,
            "a digest names one version of one table"
        );
    }

    #[test]
    fn a_digest_identifies_the_current_or_a_superseded_version() {
        let entry = source(TableId::Who2006Child);
        assert_eq!(entry.version(entry.sha256), Some(TableVersion::Current));
        let old = &entry.superseded[0];
        assert_eq!(
            entry.version(old.sha256),
            Some(TableVersion::Superseded(old))
        );
        assert_eq!(entry.version(&"0".repeat(64)), None);
        assert_eq!(
            entry.sha256_of(TableVersion::Superseded(old)),
            "cf92ceeae7a519c26b85681c38585908277da168dad700af262d4b296b007e6d"
        );
        assert_eq!(entry.sha256_of(TableVersion::Current), entry.sha256);
    }
}
