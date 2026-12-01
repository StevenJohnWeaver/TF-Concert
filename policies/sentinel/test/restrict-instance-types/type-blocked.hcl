mock "tfplan/v2" {
  module {
    source = "../../testdata/type-blocked.sentinel"
  }
}

test {
  rules = {
    main = false
  }
}
