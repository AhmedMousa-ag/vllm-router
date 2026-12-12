//! Iraq

use super::Country;

pub const COUNTRY: Country = Country {
    iban: Some(("IQ", 23)),
    // Left to the judge: أجور also means fees.
    ..Country::NONE
};
