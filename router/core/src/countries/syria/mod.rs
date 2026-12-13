//! Syria

use super::Country;

pub const COUNTRY: Country = Country {
    // Not listed, it would refuse harmless messages: معاش also means pension.
    ..Country::NONE
};
