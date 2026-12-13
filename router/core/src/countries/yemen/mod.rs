//! Yemen

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("YE", 30)),
    // Not listed, it would refuse harmless messages: معاش also means pension.
    ..Country::NONE
};
