//! Algeria

use super::Country;

pub const COUNTRY: Country = Country {
    // Not in the official IBAN registry, but its banks use this format.
    iban: Some(("DZ", 26)),
    // Not listed, it would refuse harmless messages: شهرية also means monthly, as in a monthly bill.
    ..Country::NONE
};
