mock "tfplan/v2" {
  module {
    source = "../../testdata/ami-patched.sentinel"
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
