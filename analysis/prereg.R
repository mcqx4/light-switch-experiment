# Runs the R code of the pre-registration itself, taken from preregistration.Rmd,
# so that the confirmatory analysis cannot drift away from what was registered.

prereg_code <- function(label, rmd) {
  lines <- readLines(rmd, encoding = "UTF-8")
  start <- grep(sprintf("^```\\{r %s[,}]", label), lines)
  stopifnot(length(start) == 1)
  end <- start + which(lines[-seq_len(start)] == "```")[1]
  parse(text = lines[(start + 1):(end - 1)], keep.source = FALSE)
}

assigned_name <- function(expr) {
  if (is.call(expr) && identical(expr[[1]], as.name("<-")) && is.name(expr[[2]])) {
    as.character(expr[[2]])
  } else ""
}

max_rhat <- function(fit) max(brms::rhat(fit), na.rm = TRUE)

# "If it has not converged, it is run for longer but is not changed."
run_until_converged <- function(fit, limit = 1.01, doublings = 3) {
  iter <- fit$fit@sim$iter
  while (max_rhat(fit) >= limit && doublings > 0) {
    iter <- 2 * iter
    message("R-hat ", round(max_rhat(fit), 3), ": running again with ", iter, " iterations")
    fit <- update(fit, iter = iter, warmup = iter %/% 4, seed = 20261122)
    doublings <- doublings - 1
  }
  if (max_rhat(fit) >= limit) stop("The model has not converged")
  fit
}

# Verdicts of H1-H3 by the registered decision rules.
decide <- function(env, rmd) {
  tested <- !is.null(env$m2)
  verdicts <- character()
  for (e in prereg_code("decision-rules", rmd)) {
    about_h2 <- any(c("h2", "dr2", "m2") %in% all.vars(e))
    if (about_h2 && !tested) next
    value <- eval(e, env)
    if (is.call(e) && identical(e[[1]], as.name("verdict"))) {
      verdicts[toupper(intersect(c("h1", "h2", "h3"), all.vars(e)))] <- value
    }
  }
  if (!tested) verdicts["H2"] <- "inconclusive"
  verdicts[c("H1", "H2", "H3")]
}
