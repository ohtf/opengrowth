# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# WHO's anthro's SDS for the WHO 2006 growth standard (R63), written to
# conformance/independent/anthro.json. Run by s/independent-vectors anthro,
# in a pinned container, which passes its image as IMAGE.
#
# Every day anthro gives SDS for is covered: for each sex and measurement,
# every day from birth to 1,826 days, the last before 60 months, with one
# measurement a day. Its SDS steps through nine values from -4.5 to 4.5 from
# day to day, starting differently for each sex and measurement, and the
# measurement is placed as WHO's SD tables place it: by the LMS formula to
# 3 SD, and beyond 3 SD, for weight and BMI, by WHO's restricted method.
#
# anthro_zscores() rounds its SDS to 2 decimal places, inside the function
# that joins the measurements to anthro's daily tables. So this calls
# anthro_zscore_adjusted() as the function for each measurement does, with
# WHO's SDS function wrapped to keep its result before the rounding, and
# requires the rounded result to be identical to that function's own: the
# tables, the join, and the SDS are all anthro's. Length is taken as measured
# lying before 731 days and standing from then, as WHO expects, so anthro
# converts none, and BMI is given as it is, where anthro_zscores()
# calculates it from weight and length. The output depends only on the
# pinned image and packages, so regenerating it gives the same bytes.

SNAPSHOT <- "https://p3m.dev/cran/__linux__/noble/2026-12-01"
VERSIONS <- c(anthro = "1.1.0")
OUTPUT <- "anthro.json"

library <- file.path(tempdir(), "library")
dir.create(library)
.libPaths(c(library, .libPaths()))
install.packages(names(VERSIONS), lib = library, repos = SNAPSHOT, quiet = TRUE)
for (name in names(VERSIONS)) {
  stopifnot(as.character(packageVersion(name, lib.loc = library)) == VERSIONS[[name]])
}

DAYS_IN_MONTH <- 30.4375
DAYS <- 0:1826
SDS <- c(-4.5, -3.5, -2.5, -1.5, 0, 1.5, 2.5, 3.5, 4.5)
not_oedema <- function(x) rep("n", length(x))
# For each measurement, the arguments its function in anthro passes to
# anthro_zscore_adjusted(), and that function itself.
INDICATORS <- list(
  height = list(
    name = "len", table = anthro:::growthstandards_lenanthro, flag = 6,
    zscore = anthro:::compute_zscore, restricted = FALSE,
    own = function(x, days, months, sex) anthro:::anthro_zscore_length_for_age(x, days, months, sex)
  ),
  weight = list(
    name = "wei", table = anthro:::growthstandards_weianthro, flag = c(-6, 5),
    zscore = anthro:::compute_zscore_adjusted, restricted = TRUE,
    own = function(x, days, months, sex) anthro:::anthro_zscore_weight_for_age(x, days, months, sex, not_oedema(x))
  ),
  bmi = list(
    name = "bmi", table = anthro:::growthstandards_bmianthro, flag = 5,
    zscore = anthro:::compute_zscore_adjusted, restricted = TRUE,
    own = function(x, days, months, sex) anthro:::anthro_zscore_bmi_for_age(x, days, months, sex, not_oedema(x))
  ),
  ofc = list(
    name = "hc", table = anthro:::growthstandards_hcanthro, flag = 5,
    zscore = anthro:::compute_zscore, restricted = FALSE,
    own = function(x, days, months, sex) anthro:::anthro_zscore_head_circumference_for_age(x, days, months, sex)
  )
)

# The measurement at each SDS z, as WHO's SD tables place it.
measurement_at <- function(z, lms, restricted) {
  at <- function(z) lms$m * (1 + lms$l * lms$s * z)^(1 / lms$l)
  value <- at(z)
  if (restricted) {
    high <- z > 3
    low <- z < -3
    value[high] <- (at(3) + (z - 3) * (at(3) - at(2)))[high]
    value[low] <- (at(-3) + (z + 3) * (at(-2) - at(-3)))[low]
  }
  value
}

cases <- list()
for (measurement in names(INDICATORS)) {
  indicator <- INDICATORS[[measurement]]
  for (sex in 1:2) {
    start <- 2L * (match(measurement, names(INDICATORS)) - 1L) + sex - 1L
    z <- SDS[(DAYS + start) %% length(SDS) + 1L]
    rows <- indicator$table[indicator$table$sex == sex, ]
    lms <- rows[match(DAYS, rows$age), c("l", "m", "s")]
    value <- round(measurement_at(z, lms, indicator$restricted), 2)
    stopifnot(all(is.finite(value)), all(value > 0))
    months <- DAYS / DAYS_IN_MONTH
    each <- rep(sex, length(DAYS))
    kept <- NULL
    keep <- function(y, m, l, s) {
      kept <<- indicator$zscore(y, m, l, s)
      kept
    }
    rounded <- anthro:::anthro_zscore_adjusted(
      name = indicator$name, measure = value, age_in_days = DAYS, age_in_months = months,
      sex = each, growthstandards = indicator$table, flag_threshold = indicator$flag,
      allowed_age_range = c(0, 1856), zscore_fun = keep
    )
    stopifnot(identical(rounded, indicator$own(value, DAYS, months, each)))
    sds <- ifelse(is.na(rounded[[1L]]), NA_real_, kept)
    stopifnot(identical(round(sds, 2L), rounded[[1L]]), !anyNA(sds))
    cases[[length(cases) + 1L]] <- data.frame(measurement, sex = c("male", "female")[sex], days = DAYS, value, sds)
  }
}
cases <- do.call(rbind, cases)

quote <- function(x) paste0('"', x, '"')
rows <- sprintf(
  "    [%s, %s, %d, %s, %s]",
  quote(cases$measurement), quote(cases$sex), as.integer(cases$days),
  sprintf("%.2f", cases$value), sprintf("%.17g", cases$sds)
)
writeLines(c(
  "{",
  '  "about": "WHO\'s anthro SDS for the WHO 2006 growth standard, unrounded. Generated by conformance/independent/generators/anthro.R (s/independent-vectors anthro); never hand-edited.",',
  sprintf('  "image": %s,', quote(Sys.getenv("IMAGE"))),
  sprintf('  "r": %s,', quote(R.version.string)),
  sprintf('  "repository": %s,', quote(SNAPSHOT)),
  sprintf('  "packages": {%s},', paste(sprintf("%s: %s", quote(names(VERSIONS)), quote(VERSIONS)), collapse = ", ")),
  '  "columns": ["measurement", "sex", "days", "value", "sds"],',
  '  "rows": [',
  paste0(rows, c(rep(",", length(rows) - 1), "")),
  "  ]",
  "}"
), OUTPUT)
cat(sprintf("%s: %d SDS\n", OUTPUT, nrow(cases)))
