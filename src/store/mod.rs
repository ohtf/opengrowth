// SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
// SPDX-License-Identifier: AGPL-3.0-or-later

//! Loading, verifying, and importing opengrowth reference tables.
//!
//! Tables come from two places (`spec/standard.md` section 7.2):
//!
//! - **Embedded** in the binary from `data/` (feature `embedded-data`, on by
//!   default), verified against the manifest the first time they are used.
//! - **Imported** files in a data directory, which replace the embedded
//!   table with the same identity. This lets a deployment pin or update a
//!   table without a new binary.
//!
//! Either way, the bytes must match the SHA-256 digest in
//! [`manifest::MANIFEST`] and pass the [`crate::LmsTable`] invariants, or the
//! table is refused. A file matching a superseded digest loads too, and the
//! store reports it ([`ReferenceStore::superseded`]) so that callers can
//! warn; import never copies one.

pub mod manifest;
mod parse;

use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

use crate::provenance::TableUsed;
use crate::{DataError, LmsTable, MeasurementMethod, ReferenceData, Sex, TableId};
use sha2::{Digest, Sha256};

pub use manifest::{MANIFEST, Superseded, TableSource, TableVersion, Terms};

/// A reference-data file could not be used.
#[derive(Debug, thiserror::Error)]
pub enum LoadError {
    /// The file exists but could not be read or written.
    #[error("cannot access {path}: {source}")]
    Io {
        /// The file.
        path: PathBuf,
        /// Underlying error.
        source: io::Error,
    },
    /// The file's contents do not match the manifest.
    #[error(
        "{path} does not match the expected checksum (expected {expected}, found {actual}); \
         it has been modified, truncated, or comes from a different release, and will not be used"
    )]
    Checksum {
        /// The file.
        path: PathBuf,
        /// Digest in the manifest.
        expected: &'static str,
        /// Digest of the file.
        actual: String,
    },
    /// The file matches its checksum but is not in the expected format.
    /// This would indicate a manifest error, since the digest pins the content.
    #[error("{path} is not a valid reference table: {message}")]
    Format {
        /// The file.
        path: PathBuf,
        /// What was wrong.
        message: String,
    },
}

/// Whether one manifest file is present and usable in a directory.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FileState {
    /// Not present.
    Missing,
    /// Present and matches the manifest digest.
    Verified,
    /// Present and matches a superseded digest. It will be used, with a warning.
    Superseded(&'static Superseded),
    /// Present but its digest differs. It will not be used.
    ChecksumMismatch {
        /// Digest of the file found.
        actual: String,
    },
    /// Present but unreadable.
    Unreadable {
        /// Why.
        message: String,
    },
}

/// The state of one manifest file in a directory.
#[derive(Debug, Clone)]
pub struct FileStatus {
    /// The manifest entry.
    pub source: &'static TableSource,
    /// Where it was looked for.
    pub path: PathBuf,
    /// What was found.
    pub state: FileState,
}

/// Checks every manifest file in `dir` without loading any of them.
#[must_use]
pub fn inspect(dir: &Path) -> Vec<FileStatus> {
    MANIFEST
        .iter()
        .map(|source| {
            let path = dir.join(source.file);
            let state = match fs::read(&path) {
                Err(e) if e.kind() == io::ErrorKind::NotFound => FileState::Missing,
                Err(e) => FileState::Unreadable {
                    message: e.to_string(),
                },
                Ok(bytes) => {
                    let actual = sha256_hex(&bytes);
                    match source.version(&actual) {
                        Some(TableVersion::Current) => FileState::Verified,
                        Some(TableVersion::Superseded(old)) => FileState::Superseded(old),
                        None => FileState::ChecksumMismatch { actual },
                    }
                }
            };
            FileStatus {
                source,
                path,
                state,
            }
        })
        .collect()
}

/// Where a loaded table came from.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Origin {
    /// Compiled into the binary.
    Embedded,
    /// Read from a file.
    Imported(PathBuf),
}

impl Origin {
    /// `embedded` or `imported`, as reported in provenance.
    #[must_use]
    pub const fn label(&self) -> &'static str {
        match self {
            Self::Embedded => "embedded",
            Self::Imported(_) => "imported",
        }
    }
}

/// A table file that has been verified and loaded.
#[derive(Debug, Clone)]
pub struct LoadedFile {
    /// The manifest entry it matched.
    pub source: &'static TableSource,
    /// Which version of the table it is.
    pub version: TableVersion,
    /// Where it was loaded from.
    pub origin: Origin,
}

impl LoadedFile {
    /// The digest of the file that was loaded.
    #[must_use]
    pub const fn sha256(&self) -> &'static str {
        self.source.sha256_of(self.version)
    }

    /// Where it was loaded from: the file, or its path in `data/` if embedded.
    #[must_use]
    pub fn location(&self) -> String {
        match &self.origin {
            Origin::Embedded => format!("embedded:data/{}", self.source.file),
            Origin::Imported(path) => path.display().to_string(),
        }
    }
}

/// The embedded copy of a manifest file, if this build embeds it.
#[must_use]
pub fn embedded_bytes(id: TableId) -> Option<&'static [u8]> {
    #[cfg(feature = "embedded-data")]
    {
        Some(match id {
            TableId::Uk90Preterm => include_bytes!("../../data/uk90_preterm.json").as_slice(),
            TableId::Who2006Infant => include_bytes!("../../data/who/who_infants.json").as_slice(),
            TableId::Who2006Child => include_bytes!("../../data/who/who_children.json").as_slice(),
            TableId::Uk90Child => include_bytes!("../../data/uk90_child.json").as_slice(),
            TableId::Who2007Child => {
                include_bytes!("../../data/who/who_2007_children.json").as_slice()
            }
            TableId::Who2006InfantPre2025 => {
                include_bytes!("../../data/who/pre_2025/who_infants.json").as_slice()
            }
            TableId::CdcInfant => include_bytes!("../../data/cdc_infants.json").as_slice(),
            TableId::CdcChild => include_bytes!("../../data/cdc2-20.json").as_slice(),
            TableId::Turner => include_bytes!("../../data/turner.json").as_slice(),
            TableId::Trisomy21 => include_bytes!("../../data/trisomy_21.json").as_slice(),
            TableId::Trisomy21AapInfant => {
                include_bytes!("../../data/trisomy_21_aap_infants.json").as_slice()
            }
            TableId::Trisomy21AapChild => {
                include_bytes!("../../data/trisomy_21_aap_children.json").as_slice()
            }
        })
    }
    #[cfg(not(feature = "embedded-data"))]
    {
        let _ = id;
        None
    }
}

/// Reference tables loaded from verified files.
#[derive(Debug, Default)]
pub struct ReferenceStore {
    tables: BTreeMap<parse::TableKey, LmsTable>,
    placeholders: BTreeMap<parse::TableKey, Vec<f64>>,
    loaded: Vec<LoadedFile>,
}

impl ReferenceStore {
    /// A store with no tables. Every lookup reports the table as unavailable.
    #[must_use]
    pub fn empty() -> Self {
        Self::default()
    }

    /// Every table this build embeds, verified.
    ///
    /// # Errors
    ///
    /// Only if an embedded table fails verification, which would mean the
    /// build itself is corrupt.
    pub fn embedded() -> Result<Self, LoadError> {
        let mut store = Self::empty();
        for source in MANIFEST {
            if let Some(bytes) = embedded_bytes(source.id) {
                let label = PathBuf::from(format!("embedded:data/{}", source.file));
                let (version, parsed) = verify_and_parse(source, &label, bytes)?;
                store.insert(source, version, Origin::Embedded, parsed);
            }
        }
        Ok(store)
    }

    /// Loads every manifest file present in `dir`. Missing files are simply
    /// absent from the store. A present file that fails verification is an
    /// error, and nothing is loaded.
    ///
    /// # Errors
    ///
    /// If any present file is unreadable, has the wrong checksum, or does not parse.
    pub fn load_dir(dir: &Path) -> Result<Self, LoadError> {
        Self::empty().with_dir(dir)
    }

    /// The embedded tables, with any verified files in `dir` replacing them.
    /// `dir` may be absent or not exist.
    ///
    /// # Errors
    ///
    /// As [`Self::embedded`] and [`Self::load_dir`].
    pub fn standard(dir: Option<&Path>) -> Result<Self, LoadError> {
        let store = Self::embedded()?;
        match dir {
            Some(dir) if dir.is_dir() => store.with_dir(dir),
            _ => Ok(store),
        }
    }

    /// Adds the verified files present in `dir`, each replacing any table
    /// already loaded with the same identity. A superseded version replaces
    /// it too, as the deployment chose it; [`Self::superseded`] reports it.
    ///
    /// # Errors
    ///
    /// If any present file is unreadable, has the wrong checksum, or does not
    /// parse. Then nothing from `dir` is used.
    pub fn with_dir(mut self, dir: &Path) -> Result<Self, LoadError> {
        let mut found = Vec::new();
        for source in MANIFEST {
            let path = dir.join(source.file);
            let bytes = match fs::read(&path) {
                Err(e) if e.kind() == io::ErrorKind::NotFound => continue,
                Err(source) => return Err(LoadError::Io { path, source }),
                Ok(bytes) => bytes,
            };
            let (version, parsed) = verify_and_parse(source, &path, &bytes)?;
            found.push((source, version, parsed, path));
        }
        for (source, version, parsed, path) in found {
            self.insert(source, version, Origin::Imported(path), parsed);
        }
        Ok(self)
    }

    fn insert(
        &mut self,
        source: &'static TableSource,
        version: TableVersion,
        origin: Origin,
        parsed: parse::Parsed,
    ) {
        self.tables.retain(|(id, _, _), _| *id != source.id);
        self.placeholders.retain(|(id, _, _), _| *id != source.id);
        self.loaded.retain(|f| f.source.id != source.id);
        self.tables.extend(parsed.tables);
        self.placeholders.extend(parsed.placeholders);
        self.loaded.push(LoadedFile {
            source,
            version,
            origin,
        });
        self.loaded.sort_by_key(|f| f.source.id);
    }

    /// The files that were loaded.
    #[must_use]
    pub fn loaded(&self) -> &[LoadedFile] {
        &self.loaded
    }

    /// The loaded files that are superseded versions of their tables, which
    /// callers should warn about.
    pub fn superseded(&self) -> impl Iterator<Item = (&LoadedFile, &'static Superseded)> {
        self.loaded.iter().filter_map(|file| match file.version {
            TableVersion::Superseded(old) => Some((file, old)),
            TableVersion::Current => None,
        })
    }

    /// The loaded file that provides `id`, if any.
    #[must_use]
    pub fn file_for(&self, id: TableId) -> Option<&LoadedFile> {
        self.loaded.iter().find(|f| f.source.id == id)
    }

    /// How provenance reports `id`: the file it was loaded from, the
    /// checksum of the version loaded, and whether it was embedded or
    /// imported. `None` if it is not loaded.
    #[must_use]
    pub fn table_used(&self, id: TableId) -> Option<TableUsed> {
        self.file_for(id).map(|file| TableUsed {
            table: file.source.id.as_str(),
            file: file.source.file,
            sha256: file.sha256(),
            source: file.origin.label(),
        })
    }
}

impl ReferenceData for ReferenceStore {
    fn table(
        &self,
        id: TableId,
        method: MeasurementMethod,
        sex: Sex,
    ) -> Result<&LmsTable, DataError> {
        if let Some(table) = self.tables.get(&(id, method, sex)) {
            return Ok(table);
        }
        if self.file_for(id).is_some() {
            Err(DataError::MissingMeasurement {
                table: id,
                method,
                sex,
            })
        } else {
            Err(DataError::Unavailable { table: id })
        }
    }

    fn placeholder_ages(&self, id: TableId, method: MeasurementMethod, sex: Sex) -> Option<&[f64]> {
        self.placeholders.get(&(id, method, sex)).map(Vec::as_slice)
    }
}

/// What import did with one manifest file.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ImportAction {
    /// Copied into the destination.
    Imported,
    /// Already present at the destination with the right checksum.
    AlreadyPresent,
    /// A superseded version, so not imported: import never puts an older
    /// version in place of the current one. The destination is unchanged.
    Superseded(&'static Superseded),
    /// Not found in the source directory.
    NotInSource,
}

/// The outcome of importing one manifest file.
#[derive(Debug, Clone)]
pub struct ImportOutcome {
    /// The manifest entry.
    pub source: &'static TableSource,
    /// What happened.
    pub action: ImportAction,
}

/// Copies every verified manifest file from `from` into `to`.
///
/// Every file found in `from` is fully verified (checksum and format) before
/// anything is written, so a bad file aborts the whole import. Each file is
/// written to a temporary name beside its destination and renamed into
/// place, so an interrupted import never leaves a partial table. A
/// superseded version is verified but not copied, so an import can never
/// replace a current table, embedded or imported, with an older one.
///
/// # Errors
///
/// If any source file fails verification, or a destination cannot be written.
pub fn import(from: &Path, to: &Path) -> Result<Vec<ImportOutcome>, LoadError> {
    let mut verified = Vec::new();
    let mut outcomes = Vec::new();
    for source in MANIFEST {
        let path = from.join(source.file);
        match fs::read(&path) {
            Err(e) if e.kind() == io::ErrorKind::NotFound => outcomes.push(ImportOutcome {
                source,
                action: ImportAction::NotInSource,
            }),
            Err(e) => return Err(LoadError::Io { path, source: e }),
            Ok(bytes) => match verify_and_parse(source, &path, &bytes)?.0 {
                TableVersion::Current => verified.push((source, bytes)),
                TableVersion::Superseded(old) => outcomes.push(ImportOutcome {
                    source,
                    action: ImportAction::Superseded(old),
                }),
            },
        }
    }

    for (source, bytes) in verified {
        let dest = to.join(source.file);
        let already = fs::read(&dest).is_ok_and(|existing| sha256_hex(&existing) == source.sha256);
        if !already {
            write_atomically(&dest, &bytes)?;
        }
        outcomes.push(ImportOutcome {
            source,
            action: if already {
                ImportAction::AlreadyPresent
            } else {
                ImportAction::Imported
            },
        });
    }
    outcomes.sort_by_key(|o| MANIFEST.iter().position(|s| s.id == o.source.id));
    Ok(outcomes)
}

/// Checks `bytes` against the current and superseded digests of `source`,
/// then parses them. Returns which version they are.
fn verify_and_parse(
    source: &'static TableSource,
    path: &Path,
    bytes: &[u8],
) -> Result<(TableVersion, parse::Parsed), LoadError> {
    let actual = sha256_hex(bytes);
    let Some(version) = source.version(&actual) else {
        return Err(LoadError::Checksum {
            path: path.to_owned(),
            expected: source.sha256,
            actual,
        });
    };
    let parsed = parse::tables(source.id, bytes).map_err(|message| LoadError::Format {
        path: path.to_owned(),
        message,
    })?;
    Ok((version, parsed))
}

fn write_atomically(dest: &Path, bytes: &[u8]) -> Result<(), LoadError> {
    let io_error = |path: &Path| {
        let path = path.to_owned();
        move |source| LoadError::Io { path, source }
    };
    if let Some(parent) = dest.parent() {
        fs::create_dir_all(parent).map_err(io_error(parent))?;
    }
    let mut temp_name = dest.as_os_str().to_owned();
    temp_name.push(".partial");
    let temp = PathBuf::from(temp_name);
    fs::write(&temp, bytes).map_err(io_error(&temp))?;
    fs::File::open(&temp)
        .and_then(|f| f.sync_all())
        .map_err(io_error(&temp))?;
    fs::rename(&temp, dest).map_err(io_error(dest))
}

/// Lowercase hex SHA-256 of `bytes`.
#[must_use]
pub fn sha256_hex(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    let mut hex = String::with_capacity(64);
    for byte in digest.iter() {
        write!(hex, "{byte:02x}").expect("writing to a String cannot fail");
    }
    hex
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A scratch directory, removed when the test ends, whether it passes
    /// or fails.
    struct Scratch(PathBuf);

    impl std::ops::Deref for Scratch {
        type Target = Path;
        fn deref(&self) -> &Path {
            &self.0
        }
    }

    impl AsRef<Path> for Scratch {
        fn as_ref(&self) -> &Path {
            &self.0
        }
    }

    impl Drop for Scratch {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    /// A fresh, empty scratch directory unique to this test.
    fn scratch(name: &str) -> Scratch {
        let dir =
            std::env::temp_dir().join(format!("opengrowth-data-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        Scratch(dir)
    }

    #[test]
    fn an_empty_directory_loads_nothing_and_reports_tables_unavailable() {
        let dir = scratch("empty");
        let store = ReferenceStore::load_dir(&dir).unwrap();
        assert!(store.loaded().is_empty());
        assert_eq!(
            store.table(TableId::Uk90Child, MeasurementMethod::Height, Sex::Male),
            Err(DataError::Unavailable {
                table: TableId::Uk90Child
            })
        );
        assert!(inspect(&dir).iter().all(|s| s.state == FileState::Missing));
    }

    #[test]
    fn a_tampered_file_is_refused_by_load_inspect_and_import() {
        let source = scratch("tampered-src");
        let dest = scratch("tampered-dest");
        fs::write(source.join("uk90_child.json"), br#"{"measurement": {}}"#).unwrap();

        let err = ReferenceStore::load_dir(&source).unwrap_err();
        assert!(matches!(err, LoadError::Checksum { .. }), "{err}");

        let status = inspect(&source);
        let uk90 = status
            .iter()
            .find(|s| s.source.id == TableId::Uk90Child)
            .unwrap();
        assert!(matches!(uk90.state, FileState::ChecksumMismatch { .. }));

        assert!(matches!(
            import(&source, &dest),
            Err(LoadError::Checksum { .. })
        ));
        assert_eq!(
            fs::read_dir(&dest).unwrap().count(),
            0,
            "import wrote despite failing"
        );
    }

    /// The route for a user who holds their own licence: `data/` has the
    /// layout of `rcpchgrowth`'s `data_tables`, as an import source does.
    #[test]
    fn an_import_copies_every_table_and_loads_it_as_imported() {
        let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("data");
        let dest = scratch("import");
        let outcomes = import(&source, &dest).unwrap();
        assert_eq!(outcomes.len(), MANIFEST.len());
        let store = ReferenceStore::load_dir(&dest).unwrap();
        assert_eq!(store.loaded().len(), MANIFEST.len());
        assert!(
            store
                .loaded()
                .iter()
                .all(|f| matches!(f.origin, Origin::Imported(_)))
        );
        assert!(
            store
                .table(TableId::Uk90Child, MeasurementMethod::Height, Sex::Female)
                .is_ok()
        );
        assert!(
            inspect(&dest)
                .iter()
                .all(|s| s.state == FileState::Verified)
        );
    }

    #[cfg(feature = "embedded-data")]
    #[test]
    fn embedded_tables_verify_and_cover_every_manifest_entry() {
        let store = ReferenceStore::embedded().unwrap();
        assert_eq!(store.loaded().len(), MANIFEST.len());
        assert!(store.loaded().iter().all(|f| f.origin == Origin::Embedded));
        assert!(
            store
                .loaded()
                .iter()
                .all(|f| f.version == TableVersion::Current),
            "a build embeds only current versions"
        );
        assert!(
            store
                .table(TableId::Uk90Child, MeasurementMethod::Height, Sex::Female)
                .is_ok()
        );
    }

    const WHO_CHILD: &str = "who/who_children.json";

    fn current_who_child() -> Vec<u8> {
        fs::read(
            Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("data")
                .join(WHO_CHILD),
        )
        .unwrap()
    }

    /// The WHO 2006 child table as `rcpchgrowth` 4.6.5 shipped it: the
    /// current file with the girls' height row at day 1827 given back the
    /// boys' values. Its digest proves the reconstruction exact.
    fn superseded_who_child() -> (Vec<u8>, &'static Superseded) {
        let current = String::from_utf8(current_who_child()).unwrap();
        let corrected = "\"M\": 109.4362,\n          \"S\": 0.04347";
        assert_eq!(current.matches(corrected).count(), 1);
        let old = current
            .replace(corrected, "\"M\": 109.9773,\n          \"S\": 0.04214")
            .into_bytes();
        let superseded = &manifest::source(TableId::Who2006Child).superseded[0];
        assert_eq!(sha256_hex(&old), superseded.sha256);
        (old, superseded)
    }

    fn write_file(dir: &Path, file: &str, bytes: &[u8]) {
        let path = dir.join(file);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, bytes).unwrap();
    }

    fn state_of(dir: &Path, id: TableId) -> FileState {
        inspect(dir)
            .into_iter()
            .find(|s| s.source.id == id)
            .unwrap()
            .state
    }

    #[test]
    fn a_superseded_file_loads_with_its_own_values_and_digest_and_is_reported() {
        let dir = scratch("superseded-load");
        let (old, superseded) = superseded_who_child();
        write_file(&dir, WHO_CHILD, &old);

        assert_eq!(
            state_of(&dir, TableId::Who2006Child),
            FileState::Superseded(superseded)
        );
        let store = ReferenceStore::load_dir(&dir).unwrap();
        let reported: Vec<_> = store
            .superseded()
            .map(|(file, old)| (file.source.id, old.sha256))
            .collect();
        assert_eq!(reported, [(TableId::Who2006Child, superseded.sha256)]);
        assert_eq!(
            store.table_used(TableId::Who2006Child).unwrap().sha256,
            superseded.sha256,
            "provenance names the version actually read"
        );
        let girls = store
            .table(
                TableId::Who2006Child,
                MeasurementMethod::Height,
                Sex::Female,
            )
            .unwrap();
        let day_1827 = girls.points().iter().find(|p| p.age == 5.0021).unwrap();
        assert_eq!((day_1827.m, day_1827.s), (109.9773, 0.04214));
    }

    #[cfg(feature = "embedded-data")]
    #[test]
    fn a_superseded_directory_file_still_replaces_the_embedded_table() {
        let dir = scratch("superseded-overlay");
        let (old, superseded) = superseded_who_child();
        write_file(&dir, WHO_CHILD, &old);
        let store = ReferenceStore::standard(Some(&dir)).unwrap();
        let file = store.file_for(TableId::Who2006Child).unwrap();
        assert_eq!(file.version, TableVersion::Superseded(superseded));
        assert!(matches!(file.origin, Origin::Imported(_)));
        assert_eq!(store.superseded().count(), 1);
    }

    #[test]
    fn import_never_puts_a_superseded_version_in_place_of_a_current_one() {
        let (old, superseded) = superseded_who_child();
        let old_source = scratch("superseded-old-src");
        write_file(&old_source, WHO_CHILD, &old);
        let new_source = scratch("superseded-new-src");
        write_file(&new_source, WHO_CHILD, &current_who_child());
        let dest = scratch("superseded-dest");
        let action = |outcomes: Vec<ImportOutcome>| {
            outcomes
                .into_iter()
                .find(|o| o.source.id == TableId::Who2006Child)
                .unwrap()
                .action
        };

        // Into an empty directory: verified, reported, not copied.
        let outcome = action(import(&old_source, &dest).unwrap());
        assert_eq!(outcome, ImportAction::Superseded(superseded));
        assert_eq!(state_of(&dest, TableId::Who2006Child), FileState::Missing);

        // Over a superseded copy, imported before an upgrade: replaced.
        write_file(&dest, WHO_CHILD, &old);
        let outcome = action(import(&new_source, &dest).unwrap());
        assert_eq!(outcome, ImportAction::Imported);
        assert_eq!(state_of(&dest, TableId::Who2006Child), FileState::Verified);

        // Over a current copy: left alone.
        let outcome = action(import(&old_source, &dest).unwrap());
        assert_eq!(outcome, ImportAction::Superseded(superseded));
        assert_eq!(state_of(&dest, TableId::Who2006Child), FileState::Verified);
    }

    #[cfg(feature = "embedded-data")]
    #[test]
    fn a_tampered_directory_file_is_refused_even_over_embedded_data() {
        let dir = scratch("overlay");
        fs::write(dir.join("uk90_child.json"), br#"{"measurement": {}}"#).unwrap();
        assert!(matches!(
            ReferenceStore::standard(Some(&dir)),
            Err(LoadError::Checksum { .. })
        ));
    }

    #[test]
    fn digest_is_lowercase_hex() {
        assert_eq!(
            sha256_hex(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }
}
