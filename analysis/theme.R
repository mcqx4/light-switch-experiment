library(ggplot2)

ink <- "#191919"; ink_soft <- "#666666"; hairline <- "#E4E4E4"
trial_colours <- c(genuine = "#257de0", swapped = "#f47230")

theme_report <- function() {
  theme_minimal(base_size = 11) +
    theme(text = element_text(colour = ink), axis.text = element_text(colour = ink_soft),
          axis.title = element_text(colour = ink_soft), strip.text = element_text(colour = ink, face = "bold", hjust = 0),
          panel.grid.major = element_line(colour = hairline, linewidth = 0.3), panel.grid.minor = element_blank(),
          legend.position = "top", legend.justification = "left", legend.title = element_blank(),
          plot.background = element_rect(fill = "white", colour = NA))
}

# Share of rejected answers, 95% Wilson intervals. Columns: group, panel, trial, rate, lower95, upper95.
plot_rates <- function(d) {
  ggplot(d, aes(x = 100 * rate, y = group, colour = trial)) +
    geom_linerange(aes(xmin = 100 * lower95, xmax = 100 * upper95), linewidth = 0.8,
                   position = position_dodge(width = 0.55)) +
    geom_point(aes(fill = trial), shape = 21, colour = "white", stroke = 0.9, size = 3.4,
               position = position_dodge(width = 0.55)) +
    facet_grid(rows = vars(panel), scales = "free_y", space = "free_y", switch = NULL) +
    scale_colour_manual(values = trial_colours, aesthetics = c("colour", "fill"),
                        labels = c(genuine = "Genuine answer (false rejection)", swapped = "Swapped answer (detection)")) +
    scale_x_continuous(limits = c(0, 100), breaks = seq(0, 100, 25), labels = function(x) paste0(x, "%")) +
    labs(x = "Share of answers rejected (\u201cNo\u201d)", y = NULL) +
    theme_report() + theme(panel.grid.major.y = element_blank(), panel.spacing = unit(1, "lines"),
                           strip.text.y = element_text(angle = 0, hjust = 0))
}

# Odds ratios with 90% intervals and the bounds of practical equivalence.
plot_or <- function(d) {
  ggplot(d, aes(x = median, y = label)) +
    annotate("rect", xmin = 0.5, xmax = 2, ymin = -Inf, ymax = Inf, fill = "#F0F0F0") +
    geom_vline(xintercept = 1, colour = ink_soft, linewidth = 0.4) +
    geom_linerange(aes(xmin = lower90, xmax = upper90), colour = trial_colours[[1]], linewidth = 0.8) +
    geom_point(shape = 21, fill = trial_colours[[1]], colour = "white", stroke = 0.9, size = 3.6) +
    scale_x_log10(breaks = c(0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 4, 10, 25, 50, 100),
                  labels = function(x) format(x, drop0trailing = TRUE, trim = TRUE, scientific = FALSE)) +
    labs(x = "Odds ratio of \u201cYes\u201d, log scale (median and 90% interval; grey: too small to matter)", y = NULL) +
    theme_report() + theme(panel.grid.major.y = element_blank())
}
