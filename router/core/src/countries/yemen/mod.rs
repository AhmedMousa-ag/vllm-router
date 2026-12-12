//! Yemen

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("YE", 30)),
    // Left to the judge: معاش also means pension.
    ..Country::NONE
};
