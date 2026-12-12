//! United Arab Emirates

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("AE", 23)),
    ..Country::NONE
};
