//! Local game-account identity and fishing records shared by both transports.
mod account_state;
mod fishing_report;
mod fishing_stats;
mod report_stats;

pub use account_state::{delete_stats_account, get_account_state};
pub use fishing_report::{fishing_report_stats, fishing_report_totals};
pub use fishing_stats::{FishingRun, clear_fishing_stats, get_fishing_stats, track_fishing_run};
pub use report_stats::{FishingMetric, FishingReportStats, FishingStop};
