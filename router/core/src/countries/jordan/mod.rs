//! Jordan

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("JO", 30)),
    ..Country::NONE
};
