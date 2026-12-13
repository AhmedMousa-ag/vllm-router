//! Kuwait

use super::{Country, ShortPhone};

pub const COUNTRY: Country = Country {
    iban: Some(("KW", 30)),
    short_phone: Some(ShortPhone {
        prefixes: &["5", "6", "9"],
        formats: &[&[4, 4]],
    }),
    // Not listed, it would refuse harmless messages: معاش also means pension.
    ..Country::NONE
};
