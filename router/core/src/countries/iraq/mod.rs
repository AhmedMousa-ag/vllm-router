//! Iraq

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("IQ", 23)),
    // Not listed, it would refuse harmless messages: أجور also means fees.
    ..Country::NONE
};
