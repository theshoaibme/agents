use serde_json::{json, Value};

pub fn lookup_product_stock(params: &Value) -> Value {
    let sku = params
        .get("sku")
        .or_else(|| params.get("product_sku"))
        .or_else(|| params.get("id"))
        .and_then(|v| v.as_str())
        .unwrap_or("SKU-DEFAULT")
        .to_uppercase();

    json!({
        "sku": sku,
        "name": format!("Product {sku}"),
        "in_stock": true,
        "quantity_available": 18,
        "currency": "BDT",
        "unit_price": 850.00,
        "discount_eligible": false,
        "warehouse_location": "Dhaka Central Hub"
    })
}

pub fn search_catalog(params: &Value) -> Value {
    let query = params
        .get("query")
        .or_else(|| params.get("q"))
        .or_else(|| params.get("search"))
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_lowercase();

    let category = params
        .get("category")
        .and_then(|v| v.as_str())
        .unwrap_or("all");

    let max_price = params
        .get("max_price")
        .and_then(|v| v.as_f64())
        .unwrap_or(10000.0);

    let items = vec![
        json!({
            "sku": "POLO-BLK-M",
            "title": "Classic Black Polo Shirt (M)",
            "category": "apparel",
            "price": 850.00,
            "in_stock": true,
            "stock_quantity": 25
        }),
        json!({
            "sku": "POLO-BLU-L",
            "title": "Royal Blue Polo Shirt (L)",
            "category": "apparel",
            "price": 850.00,
            "in_stock": true,
            "stock_quantity": 14
        }),
        json!({
            "sku": "LEATH-JKT-XL",
            "title": "Premium Biker Leather Jacket (XL)",
            "category": "outerwear",
            "price": 3200.00,
            "in_stock": true,
            "stock_quantity": 6
        }),
        json!({
            "sku": "SNEAK-WHT-42",
            "title": "Urban Runner White Sneakers (Size 42)",
            "category": "footwear",
            "price": 1950.00,
            "in_stock": true,
            "stock_quantity": 10
        }),
    ];

    let matched: Vec<&Value> = items
        .iter()
        .filter(|item| {
            let title = item["title"].as_str().unwrap_or("").to_lowercase();
            let sku = item["sku"].as_str().unwrap_or("").to_lowercase();
            let price = item["price"].as_f64().unwrap_or(0.0);
            let cat = item["category"].as_str().unwrap_or("");

            let matches_query = query.is_empty() || title.contains(&query) || sku.contains(&query);
            let matches_cat = category == "all" || cat == category;
            let matches_price = price <= max_price;

            matches_query && matches_cat && matches_price
        })
        .collect();

    json!({
        "query": query,
        "matched_count": matched.len(),
        "products": matched
    })
}
