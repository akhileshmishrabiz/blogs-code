//! Pure helpers for turning an S3 listing into something the UI can show.
//! No AWS calls in here, so everything is unit-testable.

use serde::Serialize;

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct ObjectSummary {
    pub key: String,
    pub size: u64,
    pub size_human: String,
    pub last_modified: Option<String>,
}

#[derive(Debug, Serialize, PartialEq)]
pub struct Listing {
    pub bucket: String,
    pub prefix: String,
    pub count: usize,
    pub total_bytes: u64,
    pub total_human: String,
    /// True when S3 had more objects than we returned (we cap at 200).
    pub truncated: bool,
    pub objects: Vec<ObjectSummary>,
}

/// Format a byte count the way humans read it: 1536 -> "1.5 KiB".
pub fn human_bytes(bytes: u64) -> String {
    const UNITS: [&str; 6] = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"];
    if bytes < 1024 {
        return format!("{bytes} B");
    }
    let mut value = bytes as f64;
    let mut unit = 0;
    while value >= 1024.0 && unit < UNITS.len() - 1 {
        value /= 1024.0;
        unit += 1;
    }
    format!("{value:.1} {}", UNITS[unit])
}

pub fn object(key: impl Into<String>, size: u64, last_modified: Option<String>) -> ObjectSummary {
    ObjectSummary {
        key: key.into(),
        size,
        size_human: human_bytes(size),
        last_modified,
    }
}

/// Build the response, largest objects first so the expensive stuff is on top.
pub fn build_listing(
    bucket: &str,
    prefix: &str,
    truncated: bool,
    mut objects: Vec<ObjectSummary>,
) -> Listing {
    objects.sort_by(|a, b| b.size.cmp(&a.size).then_with(|| a.key.cmp(&b.key)));
    let total_bytes = objects.iter().map(|o| o.size).sum();
    Listing {
        bucket: bucket.to_string(),
        prefix: prefix.to_string(),
        count: objects.len(),
        total_bytes,
        total_human: human_bytes(total_bytes),
        truncated,
        objects,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn formats_bytes() {
        assert_eq!(human_bytes(0), "0 B");
        assert_eq!(human_bytes(1023), "1023 B");
        assert_eq!(human_bytes(1536), "1.5 KiB");
        assert_eq!(human_bytes(5 * 1024 * 1024), "5.0 MiB");
        assert_eq!(human_bytes(3 * 1024 * 1024 * 1024), "3.0 GiB");
    }

    #[test]
    fn sorts_largest_first_and_totals() {
        let listing = build_listing(
            "logs",
            "2026/",
            false,
            vec![
                object("a.log", 10, None),
                object("b.log", 4096, None),
                object("c.log", 10, None),
            ],
        );
        assert_eq!(listing.count, 3);
        assert_eq!(listing.total_bytes, 4116);
        assert_eq!(listing.total_human, "4.0 KiB");
        let keys: Vec<_> = listing.objects.iter().map(|o| o.key.as_str()).collect();
        assert_eq!(keys, ["b.log", "a.log", "c.log"]);
    }

    #[test]
    fn empty_listing() {
        let listing = build_listing("empty", "", false, vec![]);
        assert_eq!(listing.count, 0);
        assert_eq!(listing.total_human, "0 B");
        assert!(!listing.truncated);
    }

    #[test]
    fn reports_truncated_listings() {
        let listing = build_listing("big", "", true, vec![object("a", 1, None)]);
        assert!(listing.truncated);
    }
}
