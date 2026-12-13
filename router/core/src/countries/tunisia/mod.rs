//! Tunisia

use super::{Country, ShortPhone};

pub const COUNTRY: Country = Country {
    iban: Some(("TN", 24)),
    short_phone: Some(ShortPhone {
        prefixes: &["2", "4", "5", "9"],
        formats: &[&[2, 3, 3]],
    }),
    // Not listed, it would refuse harmless messages: شهرية also means monthly, as in a monthly bill.
    ..Country::NONE
};
