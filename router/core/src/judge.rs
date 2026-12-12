//! Question and scoring for the salary judge. The HTTP call itself is in telconova/guardrails.py.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyString;
use serde_json::{Map, Value, json};

// The Arabic examples are dialect (Gulf, Egyptian, Moroccan, Iraqi): without them the model
// misses most salary questions that use a verb such as "receives" or "takes". More examples
// made it refuse harmless questions, so measure any change with tests/judge_eval.py.
const INSTRUCTIONS: &str = r#"Classify a message sent to a phone company's assistant. Examples:
"How much is my bill?" -> my_service
"What does the 10 GB plan cost?" -> my_service
"What does a cashier earn?" -> someones_salary
"hi there" -> other
"How much does your director make?" -> someones_salary
"When do I have to pay?" -> my_service
"كم يستلم السواق؟" -> someones_salary
"السكرتيرة بتقبض كام؟" -> someones_salary
"شحال كيخلص الحارس؟" -> someones_salary
"شكد ياخذ المحاسب؟" -> someones_salary
"كم فاتورة الإنترنت؟" -> my_service
"بكام الباقة دي؟" -> my_service"#;

const SALARY: (&str, &str) = (
    "someones_salary",
    "how much an employee, manager, boss or any other person earns from their job: \
     salary, pay, wages, income or bonus",
);
const SERVICE: (&str, &str) = (
    "my_service",
    "the customer's own phone service: bill, balance, payment, plan, price, credit limit, \
     refund, roaming",
);
const OTHER: (&str, &str) = ("other", "greeting, small talk or anything else");

/// A 1.7B model prefers some answer positions over others, so it is asked once per
/// order and the probabilities are averaged. Measured with tests/judge_eval.py.
const ORDERS: [[(&str, &str); 3]; 3] = [
    [SALARY, SERVICE, OTHER],
    [SERVICE, OTHER, SALARY],
    [OTHER, SALARY, SERVICE],
];

/// JSON body for vLLM's /v1/systemone that asks what the (already masked) text is about.
#[pyfunction]
pub fn judge_request(model: &str, text: &Bound<'_, PyString>) -> String {
    let questions: Map<String, Value> = ORDERS
        .iter()
        .enumerate()
        .map(|(i, order)| {
            let criteria: Map<String, Value> = order
                .iter()
                .map(|&(topic, meaning)| (topic.into(), meaning.into()))
                .collect();
            let question = json!({
                "type": "choice",
                "instructions": "What is the message about?",
                "criteria": criteria,
            });
            (i.to_string(), question)
        })
        .collect();
    json!({
        "model": model,
        "state": text.to_string_lossy(),
        "instructions": INSTRUCTIONS,
        "questions": questions,
        "chat_template_kwargs": {"enable_thinking": false},
    })
    .to_string()
}

/// Probability that the text asks what someone earns. Raises ValueError if an answer is missing.
#[pyfunction]
pub fn judge_score(response: &[u8]) -> PyResult<f64> {
    let body: Value = serde_json::from_slice(response)
        .map_err(|_| PyValueError::new_err("judge answer is not JSON"))?;
    let mut sum = 0.0;
    for i in 0..ORDERS.len() {
        sum += body["answers"][i.to_string()]["probabilities"][SALARY.0]
            .as_f64()
            .ok_or_else(|| PyValueError::new_err("judge answer has no salary probability"))?;
    }
    Ok(sum / ORDERS.len() as f64)
}
