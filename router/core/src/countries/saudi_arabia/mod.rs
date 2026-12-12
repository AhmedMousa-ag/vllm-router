//! Saudi Arabia

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("SA", 24)),
    ..Country::NONE
};
