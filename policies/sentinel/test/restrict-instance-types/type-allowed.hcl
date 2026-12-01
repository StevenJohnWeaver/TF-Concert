mock "tfplan/v2" {
  module {
    source = "../../testdata/type-allowed.sentinel"
  }
}

test {
  rules = {
    main = true
  }
}
