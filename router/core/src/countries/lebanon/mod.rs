//! Lebanon

use super::{Country, ShortPhone};

pub const COUNTRY: Country = Country {
    iban: Some(("LB", 28)),
    short_phone: Some(ShortPhone {
        prefixes: &["0", "7", "81"],
        formats: &[&[2, 3, 3], &[2, 6]],
    }),
    // Not listed, it would refuse harmless messages: معاش also means pension.
    ..Country::NONE
};
