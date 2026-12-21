# Reference tables

opengrowth calculates from each reference's LMS tables, the same files that `rcpchgrowth` 4.6.6 publishes. They are compiled into the program, so it needs no data files to run.

## What is in use

```sh
opengrowth data status      # every table: embedded or imported, and its terms
opengrowth data manifest    # every table's source, file, checksum, and terms
```

`data status` also shows opengrowth's data directory, where imported tables are kept, and whether each table there is verified.

## Checksums

opengrowth records the SHA-256 checksum of every table file. Each table is checked against it the first time it is read: a table that does not match is refused, and opengrowth never substitutes another table or another reference. Every result's provenance lists the tables it read, with their checksums, and whether each was embedded or imported ([Persisting results](../integrating/persisting-results.md)).

A checksum shows that a table is the file it should be, not that the file is right. So the tables themselves are checked too, on every change: every row, and its age, against its sources, such as WHO's and CDC's own published tables, Tim Cole's own copy of UK90, and the papers behind the US Down syndrome and Turner syndrome references, and every table for rows copied from the other sex or out of line with their neighbours. Two sets of rows can be checked only against the files they were copied from, because no other copy has been found: the UK Down syndrome table, whose paper gives no values, and UK90 from 23 to 25 weeks' gestation.

## Importing tables

```sh
opengrowth data import DIR
```

checks every table file in `DIR` against its recorded checksum, and copies them into opengrowth's data directory, where they are used in place of the embedded tables. `DIR` uses the layout of `rcpchgrowth`'s `data_tables` directory, so an installed `rcpchgrowth` package's directory works as it is. One file that does not match stops the import before anything is written.

Because every file must match its recorded checksum, an import cannot change opengrowth's data: it supplies an identical copy, from a source you are entitled to use. To use a directory directly, without importing it, pass `--data-dir DIR`, or set `OPENGROWTH_REFERENCE_DATA_DIR`.

## Corrected tables

When a table is corrected, its checksum changes, and opengrowth keeps the old checksum as a superseded version. A superseded copy in the data directory is still used, so that the program and its data can be upgraded separately, but `data status`, `calculate`, and `serve` warn about it, and each result's provenance gives the checksum it was calculated from. `data import` never copies a superseded version, so it cannot put an older table in place of a current one. To replace a superseded copy, import the current version, from the source that `data manifest` gives.

One table has been corrected so far. In `who-2006-child`, the girls' height row at day 1,827 held the boys' values, from `rcpchgrowth` 4.5.0 until 4.6.6 corrected it. A 4.6.5 copy is still accepted, with a warning ([hazard 2](https://github.com/ohtf/opengrowth/issues/2)).

## UK90

The UK90 tables, which UK-WHO uses up to 42 weeks' gestation and from 4 years, belong to UK Research and Innovation. opengrowth includes them for research and development only, while a licence application to UKRI is pending, and holds no licence for them: to use them, you need one from UKRI ([Licences](../about/licences.md)). If UKRI refuses, they will come out of the program, and anyone who holds a licence for UK90 will import their own copy, for example from the `data_tables` directory of an installed `rcpchgrowth` 4.6.6:

```sh
opengrowth data import /path/to/rcpchgrowth/data_tables
opengrowth data status      # the UK90 tables now show as imported
```

That route already works, and is tested.
