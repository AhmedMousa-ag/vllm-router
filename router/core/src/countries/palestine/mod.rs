//! Palestine

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("PS", 29)),
    ..Country::NONE
};
