# Demo 1 policy (OPA flavour). Query: data.terraform.policies.instance_types.deny

package terraform.policies.instance_types

import future.keywords.contains
import future.keywords.if
import future.keywords.in

allowed_types := {"t3.micro", "t3.small", "t3.medium"}

deny contains msg if {
	some rc in input.plan.resource_changes
	rc.type == "aws_instance"
	rc.mode == "managed"
	some action in rc.change.actions
	action in {"create", "update"}
	not rc.change.after.instance_type in allowed_types
	msg := sprintf("%s requests instance type %s; allowed types are %v", [rc.address, rc.change.after.instance_type, allowed_types])
}
