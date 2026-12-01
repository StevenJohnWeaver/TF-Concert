mock "tfplan/v2" {
  module {
    source = "../../testdata/ami-typo.sentinel"
  }
}
param "approved_amis" {
  value = ["ami-patched"]
}
test {
  rules = {
    main = false
  }
}
