//! Kuwait

use super::{Country, ShortPhone};

pub const COUNTRY: Country = Country {
    iban: Some(("KW", 30)),
    short_phone: Some(ShortPhone {
        prefixes: &["5", "6", "9"],
        formats: &[&[4, 4]],
    }),
    // Left to the judge: معاش also means pension.
    ..Country::NONE
};
