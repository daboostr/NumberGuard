using System;
using Microsoft.Xrm.Sdk;
using Moq;
using NumberGuard.Plugins;

internal static class Program
{
    private static int count;

    private static void Check(bool condition, string name)
    {
        count++;
        if (!condition) throw new Exception("Failed: " + name);
    }

    private static void Reject(Action action, string name)
    {
        try { action(); }
        catch (InvalidPluginExecutionException) { Check(true, name); return; }
        throw new Exception("Did not reject: " + name);
    }

    private static Mock<IPluginExecutionContext> Context(string message, Entity target)
    {
        var context = new Mock<IPluginExecutionContext>();
        context.SetupGet(x => x.MessageName).Returns(message);
        context.SetupGet(x => x.PrimaryEntityName).Returns(Policy.Table);
        context.SetupGet(x => x.InputParameters).Returns(new ParameterCollection { ["Target"] = target });
        return context;
    }

    private static IServiceProvider Provider(IPluginExecutionContext context)
    {
        var provider = new Mock<IServiceProvider>(MockBehavior.Strict);
        provider.Setup(x => x.GetService(typeof(IPluginExecutionContext))).Returns(context);
        return provider.Object;
    }

    private static Entity NewTarget()
    {
        return new Entity(Policy.Table, Guid.NewGuid())
        {
            [Policy.Phone] = "202-555-0100",
            [Policy.Contact] = new EntityReference("contact", Guid.NewGuid())
        };
    }

    private static void Main()
    {
        Check(Policy.CanonicalPhone("(202) 555-0100", true) == "+12025550100", "lower boundary");
        Check(Policy.CanonicalPhone("+1 202 555 0199", true) == "+12025550199", "upper boundary");
        Reject(() => Policy.CanonicalPhone("+12025550200", true), "above range");
        Reject(() => Policy.CanonicalPhone("+12025550099", true), "below range");
        Reject(() => Policy.CanonicalPhone("+12025550100 x4", true), "extension");
        Reject(() => Policy.CanonicalPhone("44207946012", false), "international requires plus");
        Reject(() => Policy.CanonicalPhone(null, true), "required phone");
        Check(Policy.CanonicalPhone("+442079460123", false) == "+442079460123", "optional E164");
        Reject(() => new GuardWrites("typo", null), "invalid configuration");

        var guard = new GuardWrites(null, null);
        var target = NewTarget();
        guard.Execute(Provider(Context("Create", target).Object));
        Check(target.GetAttributeValue<string>(Policy.Phone) == "+12025550100", "create canonicalizes");
        Check(target.GetAttributeValue<string>(Policy.Status) == Policy.Unknown, "create sets unknown");
        Check(!target.Contains(Policy.VoiceContact) && !target.Contains(Policy.CheckedOn), "no mapping or evidence timestamp");

        foreach (var field in new[] { Policy.Status, Policy.VoiceContact, Policy.CheckedOn })
        {
            var input = NewTarget();
            input[field] = null;
            Reject(() => guard.Execute(Provider(Context("Create", input).Object)), "create rejects " + field);
            var update = new Entity(Policy.Table) { [field] = null };
            Reject(() => guard.Execute(Provider(Context("Update", update).Object)), "update rejects " + field);
        }
        var noOwner = NewTarget();
        noOwner.Attributes.Remove(Policy.Contact);
        Reject(() => guard.Execute(Provider(Context("Create", noOwner).Object)), "missing owner");
        noOwner[Policy.Contact] = new EntityReference("account", Guid.NewGuid());
        Reject(() => guard.Execute(Provider(Context("Create", noOwner).Object)), "wrong owner type");
        noOwner[Policy.Contact] = new EntityReference("contact", Guid.Empty);
        Reject(() => guard.Execute(Provider(Context("Create", noOwner).Object)), "empty owner");
        var ownerUpdate = new Entity(Policy.Table) { [Policy.Contact] = null };
        Reject(() => guard.Execute(Provider(Context("Update", ownerUpdate).Object)), "owner immutable");

        var phoneUpdate = new Entity(Policy.Table) { [Policy.Phone] = "(202) 555-0199" };
        guard.Execute(Provider(Context("Update", phoneUpdate).Object));
        Check(phoneUpdate.GetAttributeValue<string>(Policy.Phone) == "+12025550199", "updated phone canonicalized");
        phoneUpdate[Policy.Phone] = "+12025550200";
        Reject(() => guard.Execute(Provider(Context("Update", phoneUpdate).Object)), "updated phone validated");
        var deviceUpdate = new Entity(Policy.Table) { ["ng_device"] = "Demo device" };
        guard.Execute(Provider(Context("Update", deviceUpdate).Object));
        Check(deviceUpdate.Attributes.Count == 1, "device update allowed");

        var international = NewTarget();
        international[Policy.Phone] = "+442079460123";
        new GuardWrites("allow-e164", null).Execute(Provider(Context("Create", international).Object));
        Check(international.GetAttributeValue<string>(Policy.Phone) == "+442079460123", "config applies to create");
        var emptyContext = Context("Create", NewTarget());
        emptyContext.Object.InputParameters.Clear();
        Reject(() => guard.Execute(Provider(emptyContext.Object)), "missing target");

        Console.WriteLine("Passed {0} checks.", count);
    }
}
