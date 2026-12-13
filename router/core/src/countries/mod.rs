//! What differs between Arab countries. Each has a folder with its rules (mod.rs) and the
//! sample messages (cases.json; "paraphrases" are known misses of the word rule).
//!
//! Only differences live there. Rules that hold everywhere stay in redact.rs (cards,
//! phones of 9 or more digits) and salary.rs (راتب, salaire, ...).

pub struct Country {
    /// Country code and length of its IBANs.
    pub iban: Option<(&'static str, usize)>,
    /// Local numbers too short for the general phone rule when written in groups.
    pub short_phone: Option<ShortPhone>,
    /// Regex fragments for words that clearly mean salary. Words with a second, harmless
    /// meaning are not listed: they would refuse harmless messages.
    pub salary_words: &'static [&'static str],
}

pub struct ShortPhone {
    /// First digits. Without them, ordinary pairs of numbers would look like phones.
    pub prefixes: &'static [&'static str],
    /// How the digits are grouped: [4, 4] is "5512 3456".
    pub formats: &'static [&'static [usize]],
}

impl Country {
    const NONE: Self = Self {
        iban: None,
        short_phone: None,
        salary_words: &[],
    };
}

/// Declares one module per folder and lists them all in `ALL`.
macro_rules! countries {
    ($($name:ident),* $(,)?) => {
        $(mod $name;)*
        pub static ALL: &[Country] = &[$($name::COUNTRY),*];
    };
}

countries![
    algeria,
    bahrain,
    comoros,
    djibouti,
    egypt,
    iraq,
    jordan,
    kuwait,
    lebanon,
    libya,
    mauritania,
    morocco,
    oman,
    palestine,
    qatar,
    saudi_arabia,
    somalia,
    sudan,
    syria,
    tunisia,
    united_arab_emirates,
    yemen,
];

pub fn iban_length(code: &str) -> Option<usize> {
    let (_, length) = ALL
        .iter()
        .filter_map(|c| c.iban)
        .find(|(c, _)| *c == code)?;
    Some(length)
}

pub fn short_phones() -> impl Iterator<Item = &'static ShortPhone> {
    ALL.iter().filter_map(|c| c.short_phone.as_ref())
}

pub fn salary_words() -> impl Iterator<Item = &'static str> {
    ALL.iter().flat_map(|c| c.salary_words).copied()
}
