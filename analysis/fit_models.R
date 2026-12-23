# Fits the statistical models and saves them in <folder>/fits.
#
#   Rscript analysis/fit_models.R              study data (data/)
#   Rscript analysis/fit_models.R sim/effect   simulated data
#
# The confirmatory models come from preregistration.Rmd (chunk "brms-models").

args   <- commandArgs(trailingOnly = TRUE)
root   <- getwd()
rmd    <- file.path(root, "preregistration.Rmd")
folder <- if (length(args)) args[1] else "."
stopifnot(file.exists(rmd), file.exists(file.path(folder, "data", "trials_models.csv")))
source("analysis/prereg.R")
options(mc.cores = 4, brms.silent = 2)
setwd(folder)  # the registered code reads data/trials_models.csv
dir.create("fits", showWarnings = FALSE)

env <- new.env(parent = globalenv())
for (e in prereg_code("brms-models", rmd)) {
  name <- assigned_name(e)
  if (startsWith(name, "m2") && cor(env$d$own_p, env$d$others_p, use = "complete.obs") > 0.9) {
    message(name, " is not fitted: own_p and others_p correlate above 0.9, H2 is inconclusive")
    next
  }
  eval(e, env)
  if (nzchar(name) && inherits(env[[name]], "brmsfit")) {
    env[[name]] <- run_until_converged(env[[name]])
    message(name, ": max R-hat ", round(max_rhat(env[[name]]), 4))
  }
}

# Exploratory models: same data, priors and random effects
d <- env$d
d$position_c <- (d$position - mean(range(d$position))) / diff(range(d$position))  # first to last = 1
env$e_model <- run_until_converged(brms::brm(
  yes ~ swapped_c * condition_c * model + (1 | item) + (1 | session_id),
  data = d, family = brms::bernoulli(), prior = env$priors,
  chains = 4, iter = 4000, warmup = 1000, seed = 20261122))
env$e_position <- run_until_converged(brms::brm(
  yes ~ swapped_c * condition_c * position_c + model + (1 | item) + (1 | session_id),
  data = d, family = brms::bernoulli(), prior = env$priors,
  chains = 4, iter = 4000, warmup = 1000, seed = 20261122))

fits <- mget(c("d", "m1", "m2", "m1_wide", "m2_wide", "e_model", "e_position"),
             envir = env, ifnotfound = list(NULL))
fits$data_md5 <- unname(tools::md5sum("data/trials_models.csv"))
saveRDS(fits, "fits/fits.rds")
print(decide(env, rmd))
