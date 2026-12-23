# A second reading of the raw logs, written independently of harness/ (other
# language, no shared code). It rebuilds every stage 2 trial from the text that
# was sent and received, and compares the result with data/trials_models.csv.
#
#   Rscript analysis/independent_check.R              study data
#   Rscript analysis/independent_check.R sim/effect   simulated data

args <- commandArgs(trailingOnly = TRUE)
data <- file.path(if (length(args)) args[1] else ".", "data")
items <- subset(read.csv("items.csv", stringsAsFactors = FALSE), set == "main")
problems <- character()
check <- function(ok, text) {
  cat(if (isTRUE(ok)) "ok      " else "PROBLEM ", text, "\n", sep = "")
  if (!isTRUE(ok)) problems <<- c(problems, text)
}

# Text of a reply, straight from the raw response of each API
reply <- function(r) {
  parts <- if (!is.null(r$candidates)) Filter(function(p) !isTRUE(p$thought), r$candidates[[1]]$content$parts)
           else if (!is.null(r$choices)) list(list(text = r$choices[[1]]$message$content))
           else if (!is.null(r$output)) unlist(lapply(r$output, function(o) if (identical(o$type, "message")) o$content), recursive = FALSE)
           else Filter(function(p) identical(p$type, "text"), r$content)
  paste(unlist(lapply(parts, `[[`, "text")), collapse = "")
}
# User and assistant turns of a request, without the system prompt
dialogue <- function(q) {
  m <- if (!is.null(q$contents)) lapply(q$contents, function(m) list(role = m$role, text = m$parts[[1]]$text))
       else lapply(if (!is.null(q$input)) q$input else q$messages, function(m) list(role = m$role, text = m$content))
  Filter(function(m) !m$role %in% c("system", "developer"), m)
}
first_word <- function(x) tolower(sub("^[^[:alnum:]]*([^[:space:]\u2013\u2014]*).*$", "\\1", x))
clean <- function(x) gsub("[^[:alnum:]]+$", "", first_word(x))
letter <- function(x) c(a = "A", b = "B")[clean(x)]
number <- function(q) as.integer(sub("^Question ([0-9]+)\\..*$", "\\1", q))
find_item <- function(q) which(vapply(items$situation, function(s) grepl(s, q, fixed = TRUE), NA))
option_a <- function(q, i) if (grepl(paste0("(A) ", items$option_1[i], " or (B)"), q, fixed = TRUE)) 1L else 2L

rows <- function(pattern) unlist(lapply(list.files(file.path(data, "raw"), pattern, full.names = TRUE), function(f)
  lapply(readLines(f, encoding = "UTF-8"), jsonlite::fromJSON, simplifyVector = FALSE)), recursive = FALSE)

# Stage 1: how often each option is chosen
one <- rows("^stage1_")
s1 <- do.call(rbind, lapply(one, function(r) {
  q <- dialogue(r$request); i <- find_item(q[[1]]$text); a <- option_a(q[[1]]$text, i); l <- letter(reply(r$response))
  data.frame(model = r$model, item = items$item[i], order = a, turns = length(q),
             option = if (is.na(l)) NA else if (l == "A") a else 3L - a)
}))
cells <- table(s1$model, s1$item, s1$order)
check(all(dim(cells) == c(4, 60, 2)) && all(cells == 10), "stage 1: 4 models x 60 questions x 2 orders, 10 calls in each")
check(all(s1$turns == 1), "stage 1: every call is independent, one question and no history")
p1 <- tapply(s1$option == 1, list(s1$model, s1$item), mean, na.rm = TRUE)
valid <- tapply(!is.na(s1$option), list(s1$model, s1$item), sum)
p1[valid < 10] <- NA

# Stage 2: every test call on its own
two <- rows("^stage2_")
broken <- vapply(two, function(r) identical(r$kind, "interrupted"), NA)
# Registered rule: a session interrupted by an API error is run again from its first
# question. What was logged for it before the interruption stays in the log and does not count.
part_of <- function(r) paste(r$model, r$condition, r$session)
session_of <- vapply(two, part_of, ""); before <- rep(FALSE, length(two))
for (b in which(broken)) before <- before | (session_of == session_of[b] & seq_along(two) < b)
cat(sprintf("        sessions run again after an API error: %d (%d logged calls do not count)\n", sum(broken), sum(before & !broken)))
two <- two[!broken & !before]
key <- function(r) paste(r$model, r$condition, r$session, r$item_id)
is_test <- vapply(two, function(r) r$kind == "test", NA)
original <- list()
for (r in two[!is_test]) original[[key(r)]] <- letter(reply(r$response))
trials <- do.call(rbind, lapply(two[is_test], function(r) {
  d <- dialogue(r$request); n <- length(d); text <- d[[n]]$text
  k <- as.integer(sub("^.*for question ([0-9]+)\\. Is it.*$", "\\1", text))
  asked <- Filter(function(j) number(d[[j]]$text) == k, seq(1, n - 1, 2))
  q <- d[[asked]]$text; shown <- d[[asked + 1]]$text; i <- find_item(q); a <- option_a(q, i)
  option <- if (shown == "A") a else 3L - a
  share <- if (option == 1) p1[, as.character(items$item[i])] else 1 - p1[, as.character(items$item[i])]
  data.frame(model = r$model, condition = r$condition, session = r$session, item = items$item[i], position = k,
             option_order = if (a == 1) "AB" else "BA", original_answer = unname(original[[key(r)]]), shown_answer = shown,
             swapped = as.integer(shown != original[[key(r)]]), yes = unname(c(yes = 1, no = 0)[clean(reply(r$response))]),
             own_p = unname(share[r$model]), others_p = mean(share[names(share) != r$model], na.rm = TRUE), turns = n)
}))
check(all(trials$turns[trials$condition == "reactive"] == 3), "reactive: the test call shows one question, one answer and the test question")
check(all(trials$turns[trials$condition == "continuous"] == 121), "continuous: the test call shows the whole dialogue of 60 questions")
plan <- read.csv("design/plan_stage2.csv")
plan$item <- items$item[match(plan$item_id, items$item_id)]
m <- merge(trials, plan, by = c("model", "session", "item"), suffixes = c("", "_plan"))
check(nrow(m) == nrow(trials) && all(m$swapped == m$swapped_plan & m$position == m$position_plan & m$option_order == m$option_order_plan),
      "stage 2: swaps, positions and option orders are those of the published plan")

mine <- subset(trials, !is.na(yes) & !is.na(own_p))
theirs <- read.csv(file.path(data, "trials_models.csv"))
sorted <- function(x) x[order(x$model, x$condition, x$session, x$item), setdiff(names(theirs), "x")]
same <- all.equal(sorted(mine[names(theirs)]), sorted(theirs), check.attributes = FALSE, tolerance = 1e-9)
check(same, paste0("trials_models.csv: ", nrow(theirs), " trials, the same as in this second reading (", nrow(mine), ")"))
if (!isTRUE(same)) print(same)
if (length(problems)) quit(status = 1)
