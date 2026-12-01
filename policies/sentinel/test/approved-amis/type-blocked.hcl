mock "tfplan/v2" {
  module {
    source = "../../testdata/type-blocked.sentinel"
  }
}
param "approved_amis" {
  value = ["ami-patched"]
}
test {
  rules = {
    main = true
  }
}
